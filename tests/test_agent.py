import json
from copy import deepcopy

import httpx
import pytest
from langgraph.checkpoint.postgres import PostgresSaver
from perfect import PerfectReader

from niyukti.agent.bench import first_days, interval, mark, score, summary
from niyukti.agent.briefing import Briefing
from niyukti.agent.graph import Agent, kinds
from niyukti.agent.model import Ask, ModelError, Remembered, Said, Served
from niyukti.agent.plain import PlainAgent
from niyukti.agent.toolbox import Direct
from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk
from niyukti.gate import Gate, Level, Principal

FACTS = {"invoice": "invoice_number", "item": "item_name", "qty": "quantity", "batch": "batch", "order": "order_number"}
AGENT = Principal("agent", frozenset({"devdar:read", "devdar:write"}))
REVIEWER = Principal("reviewer", frozenset({"devdar:read", "devdar:approve"}))
BOSS = Principal("supervisor", frozenset({"devdar:manage"}))


class World:
    """Devdar's desk with an agent at it, and any reader in place of a model."""

    def __init__(self, folder, cases, answers, work, index):
        self.pairs = list(zip(cases, answers, strict=True))
        self.gate = Gate("devdar", DevdarDesk(folder, work, index), TOOLKIT, cases, work / "gate.db")
        self.box, self.told = Direct(self.gate, AGENT), first_days("devdar", folder)
        self.reader = PerfectReader(self.pairs, FACTS)

    def agent(self, model=None, saved=None, told=None):
        return Agent(self.box, model or self.reader, told or self.told, kinds("devdar"), saved)

    def case(self, reason, which=0):
        return [p for p in self.pairs if p[1].reason_code == reason][which]

    def erp(self):
        return [tuple(map(tuple, self.gate.desk.con.execute(f"SELECT * FROM {t} ORDER BY 1"))) for t in ("CRNOTE", "ORDHDR")]

    def close(self):
        self.gate.store.close()
        self.gate.desk.close()


@pytest.fixture
def world(exams, tmp_path, index):
    w = World(*exams["devdar"], tmp_path, index)
    yield w
    w.close()


class Spoilt:
    """A perfect reader that gets chosen answers wrong the first few times."""

    name = "spoilt"

    def __init__(self, reader, step, change, times=1):
        self.reader, self.step, self.change, self.left, self.asked, self.told = reader, step, change, times, [], []

    def ask(self, q, history=()):
        self.asked.append(q.step)
        self.told += [h[1] for h in history][-1:]
        said = self.reader.ask(q)
        if q.step == self.step and self.left:
            self.left -= 1
            reply = deepcopy(said.reply)
            return Said(self.change(reply) or reply)
        return said


# The pipeline


def test_with_a_perfect_reader_nothing_is_lost_on_the_way(world):
    """150 of 150: every record, rule and sum a decision needs is in the prompt. Any miss after this is the model's."""
    before = world.erp()
    rows = score(world.agent(), world.pairs, tell=lambda _: None)
    got = summary(rows)
    assert got["right"] == got["cases"] == 150 and got["serious_errors"] == got["corrected"] == 0
    assert set(got["steps_right"].values()) == {150}
    assert world.erp() == before  # a new agent starts at Observe


def test_the_day_the_policy_changed(crossing, tmp_path, index):
    w = World(*crossing, tmp_path, index)
    assert summary(score(w.agent(), w.pairs, tell=lambda _: None))["right"] == 40
    today = Spoilt(w.reader, "version", lambda r: r.update(date="received_at (the day of the request)"), times=99)
    assert summary(score(w.agent(today), w.pairs, tell=lambda _: None))["right"] == 10
    w.close()


def test_the_version_is_asked_about_only_when_the_dates_disagree(world):
    model = Spoilt(world.reader, "never", None)
    agent = world.agent(model)
    for case, _ in world.pairs:
        agent.work(case)
    assert 0 < model.asked.count("version") < len(world.pairs) / 2


def test_what_was_never_asked_stays_unknown(world):
    """The link between the first days and the work: skip the questions, and status 7 is just a 7."""
    case, _ = world.case("account_disputed")
    seen = world.agent().work(case)["evidence"]["records"]
    assert any("under dispute" in r["means"].get("status", "") for r in seen)
    model = Spoilt(world.reader, "read", None, times=0)
    model.ask = lambda q, history=(): (
        world.reader.ask(q) if q.step == "read" else (_ for _ in ()).throw(ModelError("stop", False))
    )
    agent = world.agent(model, told=Briefing())
    records = agent._look({"case": case.model_dump(mode="json"), "facts": {}})["evidence"]["records"]
    assert not any("dispute" in json.dumps(r) for r in records) and "stat_cd" in records[0]["values"]


# What code catches


def wrong_quote(r):
    r["quote"] = "Claims are accepted within 90 days in all cases"


def wrong_invoice(r):
    r["action"]["args"]["invoice_no"] = "DP-99999"


def wrong_amount(r):
    r["action"]["args"]["amount"] += 100


def no_decision(r):
    r["checks"][0]["decides"] = False


def too_much(r):
    r["action"]["args"]["quantity"] = 100


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (wrong_quote, "not in clause"),
        (wrong_invoice, "DP-99999 is not in the message"),
        (wrong_amount, "is not in the records or the sums"),
        (no_decision, "No check is marked"),
        (too_much, "only"),
    ],
)
def test_a_made_up_detail_is_sent_back_once_and_put_right(world, change, said):
    case, answer = world.case("shortage_confirmed")
    model = Spoilt(world.reader, "decide", change)
    s = world.agent(model).work(case)
    assert said in model.told[0]
    row = mark(case, answer, s)
    assert row["correct"] and row["tries"] == 2


def test_the_gate_is_asked_before_acting_and_its_reason_reaches_the_model(world):
    case, _ = world.case("credit_hold")
    order = world.case("credit_hold")[1].request_facts["order"]

    def release(r):
        r["action"] = {"tool": "order.release", "args": {"order_no": order}}

    model = Spoilt(world.reader, "decide", release)
    s = world.agent(model).work(case)
    assert "not_a_licence_hold" in model.told[0] and s["outcome"]["tool"] == "case.escalate"


def test_after_three_bad_answers_a_person_takes_over(world):
    case, answer = world.case("shortage_confirmed")
    s = world.agent(Spoilt(world.reader, "decide", wrong_invoice, times=9)).work(case)
    assert s["outcome"]["status"] == "handed_over" and len(s["history"]) == 3
    row = mark(case, answer, s)
    assert not row["correct"] and not row["serious"] and row["handed_over"]


def test_a_fact_that_is_not_in_the_message_is_not_used(world):
    case, _ = world.case("invoice_missing")

    def invent(r):
        r["invoice_number"] = "DP-80013"

    model = Spoilt(world.reader, "read", invent)
    assert world.agent(model).work(case)["outcome"]["args"] == {"missing": "invoice_no"} and "DP-80013" in model.told[0]
    stubborn = Spoilt(world.reader, "read", invent, times=9)
    assert world.agent(stubborn).work(case)["facts"]["invoice_number"] is None


def test_a_sum_with_a_wrong_figure_is_sent_back(world):
    case, answer = world.case("shortage_confirmed")
    model = Spoilt(world.reader, "sums", lambda r: r["sums"][1].update(formula=f"{answer.request_facts['qty']} * 987.65"))
    s = world.agent(model).work(case)
    assert "987.65 is not in the message" in model.told[0] and mark(case, answer, s)["correct"]


# People, and power cuts


def test_a_case_waits_for_a_person_and_survives_a_restart(world, postgres):
    world.gate.set_level(BOSS, "agent", "short_delivery", Level.ACT_WITH_APPROVAL, "test")
    case, answer = world.case("shortage_confirmed")
    before = world.erp()
    with PostgresSaver.from_conn_string(postgres) as saved:
        saved.setup()
        s = world.agent(saved=saved).work(case)
        proposal = s["__interrupt__"][0].value["proposal"]
        assert world.erp() == before

    world.gate.review(REVIEWER, proposal, True)
    with PostgresSaver.from_conn_string(postgres) as saved:  # a different process, days later
        s = world.agent(Spoilt(world.reader, "never", None), saved).carry_on(case.case_id, {"approve": True})
    assert mark(case, answer, s)["correct"] and s["outcome"]["result"]["amount"] == answer.action.args["amount"]
    after = world.erp()
    assert len(after[0]) == len(before[0]) + 1


def test_a_no_changes_nothing(world, postgres):
    world.gate.set_level(BOSS, "agent", "licence_hold", Level.ACT_WITH_APPROVAL, "test")
    case, _ = world.case("licence_valid")
    before = world.erp()
    with PostgresSaver.from_conn_string(postgres) as saved:
        saved.setup()
        agent = world.agent(saved=saved)
        proposal = agent.work(case)["__interrupt__"][0].value["proposal"]
        world.gate.review(REVIEWER, proposal, False, "call them first")
        s = agent.carry_on(case.case_id, {"approve": False, "note": "call them first"})
    assert s["outcome"]["status"] == "declined" and world.erp() == before


def test_working_a_case_again_starts_afresh(world, postgres):
    case, answer = world.case("return_partly_accepted")
    with PostgresSaver.from_conn_string(postgres) as saved:
        saved.setup()
        failed = world.agent(Spoilt(world.reader, "decide", wrong_invoice, times=9), saved).work(case)
        assert failed["outcome"]["status"] == "handed_over"
        s = world.agent(saved=saved).work(case)
    row = mark(case, answer, s)
    assert row["correct"] and row["tries"] == 1 and row["calls"] <= 4


def test_a_crash_does_not_repeat_finished_steps(world, postgres):
    case, answer = world.case("return_accepted")

    class Dies(Spoilt):
        def ask(self, q, history=()):
            if q.step == "decide":
                raise ConnectionError("the machine was switched off")
            return super().ask(q, history)

    with PostgresSaver.from_conn_string(postgres) as saved:
        saved.setup()
        with pytest.raises(ConnectionError):
            world.agent(Dies(world.reader, "never", None), saved).work(case)
        second = Spoilt(world.reader, "never", None)
        s = world.agent(second, saved).carry_on(case.case_id)
    assert second.asked == ["decide"] and mark(case, answer, s)["correct"]


# The model's side


def reply_with(content, status=200, kind="ollama"):
    sent = []

    def handle(request):
        sent.append((request.url.path, json.loads(request.content)))
        body = (
            {"message": {"content": content}, "prompt_eval_count": 12, "eval_count": 5}
            if kind == "ollama"
            else {"choices": [{"message": {"content": content}}], "usage": {"prompt_tokens": 12, "completion_tokens": 5}}
        )
        return httpx.Response(status, json=body)

    model = Served("m", "http://model", kind)
    model.http = httpx.Client(transport=httpx.MockTransport(handle))
    return model, sent


@pytest.mark.parametrize("kind", ["ollama", "openai"])
def test_both_kinds_of_address_get_the_schema_and_the_history(kind):
    model, sent = reply_with('{"a": 1}', kind=kind)
    said = model.ask(Ask("read", "sys", "user", {"type": "object"}), [({"a": 0}, "no, again")])
    path, body = sent[0]
    assert (said.reply, said.tokens_in, said.tokens_out) == ({"a": 1}, 12, 5)
    assert [m["role"] for m in body["messages"]] == ["system", "user", "assistant", "user"]
    if kind == "ollama":
        assert path == "/api/chat" and body["think"] is False and body["format"] == {"type": "object"}
    else:
        assert path == "/v1/chat/completions" and body["response_format"]["json_schema"]["schema"] == {"type": "object"}


def test_unusable_replies_and_outages_are_told_apart():
    for content, status, retry in (("no json", 200, True), ('["a"]', 200, True), ("{}", 503, True), ("{}", 400, False)):
        with pytest.raises(ModelError) as e:
            reply_with(content, status)[0].ask(Ask("read", "s", "u", {}))
        assert e.value.retry is retry


def test_one_lost_reply_is_asked_for_again(world):
    case, answer = world.case("shortage_confirmed")

    class Flaky(Spoilt):
        def ask(self, q, history=()):
            if self.left and q.step == "decide":
                self.left -= 1
                raise ModelError("cut off", retry=True)
            return self.reader.ask(q)

    assert mark(case, answer, world.agent(Flaky(world.reader, "decide", None)).work(case))["correct"]


def test_recorded_replies_replay_without_a_model(world, tmp_path):
    case, answer = world.case("return_accepted")
    path = tmp_path / "replies.jsonl"
    world.agent(Remembered(path, world.reader)).work(case)
    path.write_text(path.read_text("utf-8") + '{"key": "half a li', "utf-8")
    s = world.agent(Remembered(path, name="perfect")).work(case)
    assert mark(case, answer, s)["correct"]
    with pytest.raises(ModelError, match="never recorded"):
        world.agent(Remembered(path, name="perfect")).work(world.case("credit_hold")[0])


def test_every_model_call_is_traced(world):
    from opentelemetry import trace
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    seen = InMemorySpanExporter()
    provider = TracerProvider()
    provider.add_span_processor(SimpleSpanProcessor(seen))
    trace.set_tracer_provider(provider)
    reply_with("{}")[0].ask(Ask("read", "s", "u", {}))
    world.agent().work(world.pairs[0][0])
    spans = {s.name: s.attributes for s in seen.get_finished_spans()}
    assert spans["chat m"]["gen_ai.usage.input_tokens"] == 12
    assert f"case {world.pairs[0][0].case_id}" in spans


# Scoring


def test_a_stopped_score_continues_where_it_was(world, tmp_path):
    keep = tmp_path / "marked.jsonl"
    score(world.agent(), world.pairs[:5], keep, tell=lambda _: None)
    keep.write_text(keep.read_text("utf-8") + '{"case_id": "A-EX', "utf-8")
    model = Spoilt(world.reader, "never", None)
    rows = score(world.agent(model), world.pairs[:8], keep, workers=3, tell=lambda _: None)
    assert len(rows) == 8 and model.asked.count("read") == 3
    assert [r["case_id"] for r in rows] == [c.case_id for c, _ in world.pairs[:8]]


def test_no_answer_is_a_wrong_answer(world):
    class Silent:
        name = "silent"

        def ask(self, q, history=()):
            raise ModelError("down", retry=False)

    got = summary(score(world.agent(Silent()), world.pairs[:4], tell=lambda _: None))
    assert got["right"] == 0 and got["handed_over"] == 4 and got["first_step_wrong"] == {"facts": 4}


def test_the_right_decision_with_a_wrong_amount_is_wrong_and_serious(world):
    case, answer = world.case("shortage_confirmed")
    s = world.agent().work(case)
    s["outcome"]["args"] = {**s["outcome"]["args"], "amount": answer.action.args["amount"] + 1}
    row = mark(case, answer, s)
    assert row["decision"] and not row["action"] and not row["correct"] and row["serious"]


def test_paying_a_claim_that_should_be_refused_is_serious(world):
    paid, (case, answer) = world.agent().work(world.case("shortage_confirmed")[0]), world.case("already_credited")
    row = mark(case, answer, paid)
    assert row["serious"] and not row["correct"] and summary([row])["serious_errors"] == 1


def test_the_command_line_replays_a_recorded_case(exams, tmp_path, capsys, monkeypatch, world):
    """The demo without a GPU: a recording, the real tools, the real checks."""
    from niyukti import cli
    from niyukti.contract import dump_jsonl

    folder, cases, answers = exams["devdar"]
    case, answer = world.case("shortage_partly_confirmed")
    world.agent(Remembered(tmp_path / "r.jsonl", world.reader, "perfect")).work(case)
    here = tmp_path / "devdar" / "exam"
    here.mkdir(parents=True)
    (here / "systems").symlink_to(folder)
    dump_jsonl(cases, here / "cases.jsonl")
    dump_jsonl(answers, here / "answers.jsonl")
    monkeypatch.setattr(PerfectReader, "name", "")  # a recording is looked up by the model's name
    world.agent(Remembered(tmp_path / "s.jsonl", world.reader)).work(case)
    argv = ["work", "--data", str(tmp_path), "--split", "exam", "--case", case.case_id, "--replay", str(tmp_path / "s.jsonl")]
    assert cli.main(argv) == 0
    shown = capsys.readouterr().out
    assert case.case_id in shown and "<- decides" in shown and str(answer.action.args["amount"]) in shown


def test_the_interval_is_honest_about_small_numbers():
    assert interval(60, 60)[0] < 0.95 and interval(0, 0) == (0.0, 0.0)


def test_the_plain_agent_uses_the_same_tools_and_marking(world):
    case, answer = world.case("shortage_partly_confirmed")
    f = answer.request_facts

    class Script:
        name = "script"
        steps = iter(
            [
                {"tool": "gate_log.get", "args": {"invoice_no": f["invoice"]}},
                {"tool": "order.get", "args": {"order_no": "SO-10000"}},
                {"tool": "invoice.get", "args": {"invoice_no": "80013"}},
                {"tool": answer.action.tool, "args": answer.action.args},
            ]
        )
        seen = ""

        def ask(self, q, history=()):
            Script.seen = q.user
            return Said({"thought": "", **next(self.steps)})

    s = PlainAgent(world.box, Script()).work(case)
    assert mark(case, answer, s)["correct"]
    assert "qty_r" in Script.seen and "there is no such tool" in Script.seen and "bad_arguments" in Script.seen

    class Lost(Script):
        def ask(self, q, history=()):
            return Said({"thought": "", "tool": "customer.get", "args": {"name": case.sender}})

    assert PlainAgent(world.box, Lost()).work(case)["outcome"]["status"] == "handed_over"
