"""Every trap in the catalogue has to exist in the data, or discovery is scored on fiction."""

import csv
import json
import sqlite3

import pytest
from openpyxl import load_workbook

from niyukti.companies import NAMES
from niyukti.companies.konkan import soap
from niyukti.companies.thar import api
from niyukti.companies.traps import traps

SPEECH = "injected_instruction"  # lives in messages, not in a company's systems


@pytest.mark.parametrize("name", NAMES)
def test_catalogue_matches_the_cases(exams, name):
    listed = {t.id: t for t in traps(name)}
    used = {t for a in exams[name][2] for t in a.traps} - {SPEECH}
    assert len(listed) == 12
    assert used == {t.id for t in listed.values() if t.affects_cases}


def test_devdar_discovery_traps_are_planted(exams):
    folder = exams["devdar"][0]
    con = sqlite3.connect(folder / "erp.db")

    def one(sql):
        return con.execute(sql).fetchone()[0]

    assert one("SELECT COUNT(*) FROM (SELECT cust_nm FROM CUSTMST GROUP BY cust_nm, lic_no HAVING COUNT(*)>1)") >= 2
    assert one("SELECT COUNT(*) FROM INVDTL WHERE inv_no NOT IN (SELECT inv_no FROM INVHDR)") >= 2
    assert one("SELECT COUNT(*) FROM BTCHMST WHERE date(exp_dt,'+1 day') NOT LIKE '%-01'") == 0
    for table, col, code in (("CUSTMST", "stat_cd", 7), ("ORDHDR", "hold_cd", "X"), ("LICREG", "vrf_fl", "P")):
        assert one(f"SELECT COUNT(*) FROM {table} WHERE {col}='{code}'") > 0
        assert one(f"SELECT COUNT(*) FROM CODES WHERE tbl='{table}' AND cd='{code}'") == 0
    names = {r[0] for r in con.execute("SELECT itm_nm FROM ITMMST")}
    typed = [r[0] for r in load_workbook(folder / "price_list.xlsx").active.iter_rows(min_row=4, values_only=True)]
    assert any(t not in names for t in typed)


def test_konkan_discovery_traps_are_planted(exams):
    folder = exams["konkan"][0]
    lr = next(a.request_facts["lr"] for a in exams["konkan"][2] if "lr" in a.request_facts)
    by_lr = soap.read(soap.handle(folder, soap.ask(lr))[1])
    assert soap.read(soap.handle(folder, soap.ask(by_lr["ConsgnNo"]))[1]) == by_lr
    header = next(csv.reader((folder / "sensor_logs.csv").open()))
    assert header == ["device", "ts", "temp"]  # no unit, no time zone


def test_thar_discovery_traps_are_planted(exams):
    folder = exams["thar"][0]
    stored = json.loads((folder / "service_db.json").read_text())["customers"]
    hidden = next(c for c in stored if c["archived"])
    assert api.get(folder, "customers", {"id": hidden["id"]})[1]["data"] == []
    assert len(api.fetch_all(folder, "customers", id=hidden["id"], includeArchived="true")) == 1
    status, first = api.get(folder, "customers")
    assert status == 200 and len(first["data"]) == 25 and first["nextPage"] == 2
