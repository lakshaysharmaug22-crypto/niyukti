"""The console's server, asked the way the page asks it, and the recording the hosted page plays."""

import hashlib
import json
import threading
import time
from pathlib import Path

import httpx
import pytest
import uvicorn
from langgraph.checkpoint.memory import InMemorySaver
from perfect import PerfectReader
from starlette.testclient import TestClient
from test_agent import AGENT, FACTS

from niyukti.agent.bench import first_days
from niyukti.agent.graph import Agent, kinds
from niyukti.agent.model import ModelError
from niyukti.agent.toolbox import Direct
from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk
from niyukti.console import create_app
from niyukti.gate import Gate, Level, Principal
from niyukti.gate.odds import acts_alone
from niyukti.gate.trust import BARS, LOOKS, Trust

DEMO = Path(__file__).parent.parent / "web" / "public" / "demo.json"
RULE = Principal("promotion-rule", frozenset({"devdar:manage"}))
OURS = {"x-niyukti": "1"}


@pytest.fixture
def desk(exams, tmp_path, index):
    """The app with a perfect reader behind it, everything at Act with approval."""
    systems, cases, answers = exams["devdar"]
    pairs = list(zip(cases, answers, strict=True))
    gate = Gate("devdar", DevdarDesk(systems, tmp_path, index), TOOLKIT, cases)
    for kind in kinds("devdar"):
        gate.set_level(RULE, "agent", kind, Level.ACT_WITH_APPROVAL, "test")
    reader = PerfectReader(pairs, FACTS)
    agent = Agent(Direct(gate, AGENT), reader, first_days("devdar", systems), kinds("devdar"), InMemorySaver())
    app = create_app(gate, agent, Trust(gate, RULE), cases)
    return TestClient(app, base_url="http://127.0.0.1", headers=OURS), gate, pairs, reader


def steps(reply):
    assert reply.status_code == 200, reply.text
    assert reply.text.endswith("event: end\ndata: {}\n\n")
    return [json.loads(part[6:]) for part in reply.text.split("\n\n") if part.startswith("data: ")]


def one(pairs, reason):
    return next((c, a) for c, a in pairs if a.reason_code == reason)


def test_a_case_from_message_to_credit_note(desk):
    web, gate, pairs, _ = desk
    case, answer = one(pairs, "shortage_confirmed")
    told = steps(web.post(f"/api/work/{case.case_id}"))
    assert [s["step"] for s in told] == ["read", "look", "version", "sums", "decide", "check", "waiting"]
    assert told[-1]["data"]["args"] == answer.action.args
    assert gate.store.con.execute("SELECT count(*) FROM actions").fetchone()[0] == 0  # nothing before a person says yes
    ended = steps(web.post(f"/api/review/{case.case_id}?approve=yes"))
    assert ended[-1]["step"] == "act" and ended[-1]["data"]["outcome"]["result"]["amount"] == answer.action.args["amount"]
    assert web.post(f"/api/review/{case.case_id}?approve=yes").status_code == 409  # one question, one answer


def test_no_means_nothing_is_written(desk):
    web, gate, pairs, _ = desk
    case, _ = one(pairs, "shortage_confirmed")
    web.post(f"/api/work/{case.case_id}")
    out = steps(web.post(f"/api/review/{case.case_id}?approve=no&note=ask+again"))[-1]["data"]["outcome"]
    assert out["status"] == "declined" and out["note"] == "ask again"
    assert gate.store.con.execute("SELECT count(*) FROM actions").fetchone()[0] == 0


def test_another_site_cannot_act_through_the_browser(desk):
    web, gate, pairs, _ = desk
    case = pairs[0][0].case_id
    stranger = TestClient(web.app, base_url="http://127.0.0.1")
    for path in (f"/api/work/{case}", f"/api/review/{case}?approve=yes", "/api/level"):
        assert stranger.post(path).status_code == 403
    pointed_here = TestClient(web.app, base_url="http://evil.example", headers=OURS)
    assert pointed_here.post(f"/api/work/{case}").status_code == 400
    assert not gate.waiting(Principal("reviewer", frozenset({"devdar:approve"})))


def test_a_model_that_fails_ends_the_stream_and_frees_the_desk(desk):
    web, _, pairs, reader = desk
    case, answer = one(pairs, "shortage_confirmed")
    ask = reader.ask

    def broken(q, history=()):
        if q.step == "decide":
            raise ModelError("the model is not answering", retry=False)
        return ask(q, history)

    reader.ask = broken
    told = steps(web.post(f"/api/work/{case.case_id}"))
    assert told[-1]["step"] == "stopped" and "not answering" in told[-1]["data"]["why"]
    reader.ask = ask
    assert steps(web.post(f"/api/work/{case.case_id}"))[-1]["data"]["args"] == answer.action.args


def test_a_page_closed_half_way_frees_the_desk(desk):
    """The desk works one case at a time, so an abandoned one must not hold it."""
    web, _, pairs, reader = desk
    ask, port = reader.ask, 8127
    reader.ask = lambda q, history=(): (time.sleep(0.2), ask(q, history))[1]
    server = uvicorn.Server(uvicorn.Config(web.app, port=port, log_level="error"))
    thread = threading.Thread(target=server.run, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.02)
    first, second = (c.case_id for c, _ in pairs[:2])
    with httpx.Client(base_url=f"http://127.0.0.1:{port}", headers=OURS, timeout=20) as http:
        with http.stream("POST", f"/api/work/{first}") as r:
            next(r.iter_lines())
        assert steps(http.post(f"/api/work/{second}"))
        assert steps(http.post(f"/api/work/{first}"))
    server.should_exit = True
    thread.join(5)


def test_the_other_pages(desk):
    web, gate, pairs, _ = desk
    listed = web.get("/api/cases").json()
    assert len(listed) == 60 and {c["level"] for c in listed} == {"ACT_WITH_APPROVAL"}
    assert "answer" not in json.dumps(listed) and "reason_code" not in json.dumps(listed)
    assert web.post("/api/work/none").status_code == 404
    assert web.post("/api/level", json={"task": "expiry_return", "level": "ANYTHING"}).status_code == 400
    assert web.post("/api/level", json={"task": "expiry_return", "level": "OBSERVE"}).status_code == 200
    assert gate.level("agent", "expiry_return") is Level.OBSERVE
    steps(web.post(f"/api/work/{pairs[0][0].case_id}"))
    log = web.get("/api/log").json()
    assert log["broken_at"] is None and holds(log["entries"])


# The recording


def holds(entries):
    """The same check the page runs, from the fields as they are sent."""
    prev = entries[0]["prev"]
    for e in entries:
        text = "\x1f".join([prev, str(e["n"]), e["at"], e["who"], e["event"], e["body"]])
        if e["prev"] != prev or hashlib.sha256(text.encode()).hexdigest() != e["hash"]:
            return False
        prev = e["hash"]
    return True


@pytest.fixture(scope="module")
def demo():
    return json.loads(DEMO.read_text("utf-8"))


def test_the_recorded_log_holds_and_a_change_shows(demo):
    log = demo["rollout"]["log"]
    assert holds(log)
    for field in ("who", "body", "at", "event"):
        assert not holds([{**e, field: e[field] + " "} if i == 9 else e for i, e in enumerate(log)])


def test_the_recording_says_who_read_it(demo):
    """If neither is a real model the page has to say so, and it goes by these two fields."""
    for reader in (demo["reader"], demo["rollout"]["reader"]):
        assert reader["real"] is (reader["name"] != "a stand-in reader")


def test_the_recorded_numbers_add_up(demo):
    days, said = demo["rollout"]["days"], demo["rollout"]["summary"]
    assert said["cases"] == len(days) == 600
    assert said["agent_right"] == sum(d["right"] for d in days)
    alone = [d for d in days if d["level"] == "ACT_ALONE"]
    assert said["alone"] == len(alone) and said["alone_wrong"] == sum(not d["right"] for d in alone)
    assert len(said["moves"]) == sum(d["move"] is not None for d in days)
    assert demo["rule"] == {"looks": list(LOOKS), "bars": {k.name: v for k, v in BARS.items()}}
    for row in demo["odds"][::7]:
        assert row["ours"] == round(acts_alone(row["quality"]), 4)
        assert row["easy"] == round(acts_alone(row["quality"], easy=True), 4)


def test_every_story_ends_and_no_exam_case_is_shown(demo):
    for s in demo["stories"]:
        assert not s["id"].startswith("A-EX")
        assert s["steps"][-1]["step"] in ("act", "waiting", "check", "stopped")
        if s["steps"][-1]["step"] == "waiting":
            assert s["approved"][-1]["step"] == s["declined"][-1]["step"] == "act"
