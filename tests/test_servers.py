import pytest
from fastapi.testclient import TestClient

from niyukti.companies import load
from niyukti.companies.konkan import soap
from niyukti.servers import BURST, create_app


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    root = tmp_path_factory.mktemp("served")
    return root, {n: load(n).build("exam", root / n / "exam" / "systems") for n in ("konkan", "thar")}


def test_soap_over_http(world):
    root, built = world
    client = TestClient(create_app(root, "exam"))
    lr = next(a.request_facts["lr"] for a in built["konkan"][1] if "lr" in a.request_facts)
    ok = client.post("/konkan/ShipmentService", content=soap.ask(lr))
    assert ok.status_code == 200 and soap.read(ok.text)["LrNo"] == lr
    assert client.post("/konkan/ShipmentService", content="<oops").status_code == 500


def test_rest_pages_and_rate_limit(world):
    root, _ = world
    now = [0.0]
    client = TestClient(create_app(root, "exam", clock=lambda: now[0]))
    assert client.get("/thar/v1/customers").json()["nextPage"] == 2
    assert client.get("/thar/v1/customers", params={"colour": "red"}).status_code == 400
    assert client.get("/thar/v1/secrets").status_code == 404
    codes = [client.get("/thar/v1/parts").status_code for _ in range(BURST)]
    assert codes.count(429) == 3
    now[0] += 1
    assert client.get("/thar/v1/parts").status_code == 200
