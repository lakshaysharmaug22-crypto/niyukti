import hashlib
from dataclasses import replace

import pytest

from niyukti.discovery import discover, score
from niyukti.discovery.run import Customer, examine
from niyukti.discovery.systems import Systems, open_systems


@pytest.fixture(scope="module")
def devdar(exams):
    return exams["devdar"][0]


@pytest.fixture(scope="module")
def systems(devdar):
    return open_systems(devdar)


def edit(systems: Systems, table: str, column: str, change) -> Systems:
    """The same company with one column's values changed."""
    out = []
    for t in systems.tables:
        if t.name == table:
            at = t.columns.index(column)
            t = replace(t, rows=tuple((*r[:at], change(r[at], i), *r[at + 1 :]) for i, r in enumerate(t.rows)))
        out.append(t)
    return replace(systems, tables=tuple(out))


def asked(systems: Systems) -> set[tuple[str, str]]:
    return {(q.kind, q.about) for q in examine(systems).questions}


def test_maps_devdar_and_asks_about_every_trap(devdar):
    s = score(discover(devdar), "devdar")
    assert s.fields_right / s.fields >= 0.9, s.wrong
    assert not s.missed
    assert len(s.extra) <= 3


@pytest.mark.parametrize(("company", "raised"), [("konkan", 2), ("thar", 2)])
def test_rules_written_for_devdar_do_not_carry_over(exams, company, raised):
    """The README quotes these. They are low, and that is the point: this is what a model has to beat."""
    s = score(discover(exams[company][0]), company)
    assert len(s.asked) == raised and len(s.asked) + len(s.missed) == 12


def test_joins_point_at_the_owner(devdar):
    joins = {(x.child, x.parent) for x in discover(devdar).links}
    assert {("LICREG.cust_cd", "CUSTMST.cust_cd"), ("INVDTL.inv_no", "INVHDR.inv_no"), ("INVDTL.btch", "BTCHMST.btch")} <= joins
    assert ("LICREG.cust_cd", "ORDHDR.cust_cd") not in joins, "orders do not own licences"
    assert ("BTCHMST.btch", "INVDTL.btch") not in joins


def test_looking_changes_nothing(devdar):
    def prints():
        return {p: hashlib.sha256(p.read_bytes()).hexdigest() for p in devdar.rglob("*") if p.is_file()}

    before = prints()
    discover(devdar)
    assert prints() == before


# A check that only ever sees one company could be recognising that company. Move each trap and look again.


def test_code_question_follows_the_code(systems):
    renamed = edit(systems, "CUSTMST", "stat_cd", lambda v, _: 4 if v == 7 else v)
    assert ("undocumented_code", "CUSTMST.stat_cd=4") in asked(renamed)
    assert ("undocumented_code", "CUSTMST.stat_cd=7") not in asked(renamed)
    fixed = edit(systems, "CUSTMST", "stat_cd", lambda v, _: 1 if v == 7 else v)
    assert not any(a.startswith("CUSTMST.stat_cd") for _, a in asked(fixed))
    elsewhere = edit(systems, "INVHDR", "stat_cd", lambda v, i: 9 if i < 3 else v)
    assert ("undocumented_code", "INVHDR.stat_cd=9") in asked(elsewhere)


def test_date_question_follows_the_format(systems):
    def turn(v, _):
        y, m, d = v.split("-")
        return f"{d}-{m}-{y}"

    moved = edit(systems, "ORDHDR", "ord_dt", turn)
    assert ("day_month_order", "ORDHDR.ord_dt") in asked(moved)
    assert ("day_month_order", "ORDHDR.ord_dt") not in asked(systems)


def test_month_end_question_needs_every_date_to_be_one(systems):
    mixed = edit(systems, "BTCHMST", "exp_dt", lambda v, i: v[:8] + "15" if i == 0 else v)
    assert ("month_end", "BTCHMST.exp_dt") not in asked(mixed)


def test_missing_parent_question_goes_when_the_rows_match(systems):
    heads = set(systems.table("INVHDR").column("inv_no"))
    any_head = sorted(heads)[0]
    whole = edit(systems, "INVDTL", "inv_no", lambda v, _: v if v in heads else any_head)
    assert ("missing_parent", "INVDTL.inv_no") not in asked(whole)


def test_one_policy_raises_no_version_question(systems):
    single = replace(systems, documents=tuple(d for d in systems.documents if d.name != "returns_policy_v2"))
    assert not {k for k, _ in asked(single)} & {"document_versions", "version_date"}


def test_customer_volunteers_nothing(devdar):
    q = next(q for q in discover(devdar).questions if q.kind == "undocumented_code")
    customer = Customer("devdar")
    assert customer.reply(q) is not None
    assert customer.reply(replace(q, about="CUSTMST.stat_cd=1")) is None
