"""The gate over a real socket, with the official MCP client and the standard sign-in flow."""

import socket
import threading
import time

import anyio
import httpx
import jwt
import pytest
import uvicorn
from mcp import Client
from mcp.client.oauth import ClientCredentialsAuth

from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk
from niyukti.gate import Gate, Level, Principal
from niyukti.gate.server import create_app
from niyukti.gate.signin import TOKEN_LIFE, Issuer
from niyukti.gate.signin import Client as Account

BOSS = Principal("supervisor", frozenset({"devdar:manage"}))


@pytest.fixture(scope="module")
def desk(exams, tmp_path_factory):
    folder, cases, answers = exams["devdar"]
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = s.getsockname()[1]
    url, work, ahead = f"http://127.0.0.1:{port}", tmp_path_factory.mktemp("desk"), [0.0]
    gate = Gate("devdar", DevdarDesk(folder, work), TOOLKIT, cases, work / "gate.db")
    rights = {"agent": {"read", "write"}, "reviewer": {"read", "approve"}, "supervisor": {"read", "manage"}}
    made = [Account.new(n, {f"devdar:{x}" for x in r}) for n, r in rights.items()]
    issuer = Issuer(url, f"{url}/mcp", [c for c, _ in made], clock=lambda: time.time() + ahead[0])
    server = uvicorn.Server(uvicorn.Config(create_app(gate, issuer), port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    yield url, gate, answers, {c.name: s for c, s in made}, issuer, ahead
    server.should_exit = True
    thread.join(5)


def token(url, name, secret, **more):
    return httpx.post(
        f"{url}/token", data={"grant_type": "client_credentials", "client_id": name, "client_secret": secret} | more
    )


def bearer(url, secrets, name):
    return {"Authorization": "Bearer " + token(url, name, secrets[name]).json()["access_token"]}


def test_an_agent_works_a_case_and_a_person_approves_it(desk):
    url, gate, answers, secrets, _, _ = desk
    gate.set_level(BOSS, "agent", "licence_hold", Level.ACT_WITH_APPROVAL, "test")
    a = next(a for a in answers if a.action.tool == "order.release")
    order = a.action.args["order_no"]

    async def work():
        scopes = ["devdar:read", "devdar:write"]
        auth = ClientCredentialsAuth(f"{url}/mcp", issuer=url, client_id="agent", client_secret=secrets["agent"], scopes=scopes)
        async with Client(f"{url}/mcp", auth=auth) as client:
            tools = {t.name: t for t in (await client.list_tools()).tools}
            seen = await client.call_tool("order.get", {"case_id": a.case_id, "order_no": order})
            asked = await client.call_tool("order.release", {"case_id": a.case_id, "order_no": order})
            wrong = await client.call_tool(
                "credit_note.create",
                {"case_id": a.case_id, "invoice_no": "DP-10000", "item_code": "IT1", "quantity": 1, "amount": 1.0},
            )
            return tools, seen, asked, wrong

    tools, seen, asked, wrong = anyio.run(work)
    assert set(tools) == {t.name for t in TOOLKIT}
    assert tools["invoice.get"].annotations.read_only_hint and tools["order.release"].annotations.destructive_hint
    assert tools["credit_note.create"].input_schema["properties"]["invoice_no"]["pattern"] == r"^DP-\d{5}$"
    assert seen.structured_content["result"]["rows"][0]["hold_cd"] == "L"
    assert asked.structured_content["status"] == "waiting"
    assert wrong.is_error and "wrong_kind_of_case" in wrong.content[0].text

    who = bearer(url, secrets, "reviewer")
    queue = httpx.get(f"{url}/desk/waiting", headers=who).json()["waiting"]
    assert [p["args"] for p in queue] == [{"order_no": order}]
    pid = queue[0]["id"]
    assert (
        httpx.post(f"{url}/desk/review/{pid}", json={"approve": True}, headers=bearer(url, secrets, "agent")).status_code == 403
    )
    assert httpx.post(f"{url}/desk/review/{pid}", json={"approve": "yes"}, headers=who).status_code == 400
    assert httpx.post(f"{url}/desk/review/{pid}", json={"approve": True}, headers=who).json()["status"] == "done"
    assert httpx.post(f"{url}/desk/review/{pid}", json={"approve": True}, headers=who).status_code == 409
    assert gate.desk.rows("SELECT hold_cd FROM ORDHDR WHERE ord_no=?", order) == [{"hold_cd": None}]


def test_only_a_supervisor_changes_levels(desk):
    url, _, _, secrets, _, _ = desk
    body = {"agent": "agent", "task": "expiry_return", "level": "ACT_ALONE", "why": "test"}
    for name, code in (("agent", 403), ("reviewer", 403), ("supervisor", 200)):
        assert httpx.post(f"{url}/desk/level", json=body, headers=bearer(url, secrets, name)).status_code == code
    assert (
        httpx.post(f"{url}/desk/level", json=body | {"level": "GOD"}, headers=bearer(url, secrets, "supervisor")).status_code
        == 400
    )


def test_tokens_that_must_not_work(desk):
    url, _, _, secrets, issuer, ahead = desk

    def status(value: str) -> int:
        call = {"jsonrpc": "2.0", "id": 1, "method": "tools/list", "params": {}}
        headers = {"Authorization": f"Bearer {value}", "Accept": "application/json, text/event-stream"}
        return httpx.post(f"{url}/mcp", json=call, headers=headers).status_code

    good = token(url, "agent", secrets["agent"]).json()["access_token"]
    claims = jwt.decode(good, options={"verify_signature": False})
    assert status(good) != 401
    assert status("nonsense") == 401
    assert status(jwt.encode(claims, "guess" * 8, algorithm="HS256")) == 401
    assert status(jwt.encode(claims, None, algorithm="none")) == 401
    assert status(jwt.encode(claims | {"aud": "http://elsewhere/mcp"}, issuer.key, algorithm="ES256")) == 401
    assert status(jwt.encode(claims | {"iss": "http://elsewhere"}, issuer.key, algorithm="ES256")) == 401
    head, _, tail = good.split(".")
    forged = jwt.encode(claims | {"scope": "devdar:read devdar:approve"}, issuer.key, algorithm="ES256").split(".")[1]
    assert status(f"{head}.{forged}.{tail}") == 401
    ahead[0] = TOKEN_LIFE + 1
    try:
        assert status(good) == 401
    finally:
        ahead[0] = 0.0
    assert httpx.get(f"{url}/desk/waiting").status_code == 401


def test_sign_in_gives_away_nothing_and_never_adds_rights(desk):
    url, _, _, secrets, _, _ = desk
    wrong, unknown = token(url, "agent", "x"), token(url, "nobody", "x")
    assert wrong.status_code == unknown.status_code == 401 and wrong.json() == unknown.json()
    assert token(url, "agent", secrets["agent"], scope="devdar:read devdar:approve").json()["scope"] == "devdar:read"


def test_one_account_cannot_both_act_and_approve():
    both, _ = Account.new("too_much", {"devdar:write", "devdar:approve"})
    with pytest.raises(ValueError, match="may not both act and approve"):
        Issuer("http://a", "http://a/mcp", [both])
