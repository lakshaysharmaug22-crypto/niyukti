"""niyukti build | check | lock | stats | serve | discover | desk | search | work | score | console"""

from __future__ import annotations

import argparse
import shutil
import sys
from collections import Counter
from pathlib import Path

from niyukti import audit
from niyukti.companies import NAMES, load
from niyukti.contract import dump_jsonl, load_answers, load_cases, write_schemas
from niyukti.lock import differences, fingerprint, write_lock
from niyukti.splits import SPLITS

ROOT = Path(__file__).resolve().parent.parent
DATA, EXAMS, LOCK = ROOT / "data", ROOT / "exams", ROOT / "exams" / "LOCK.json"


CROSSING = ("devdar", "crossing")  # not a split: forty extra cases that cross the day the policy changed


def pairs() -> list[tuple[str, str]]:
    return [(c, s) for c in NAMES for s, split in SPLITS.items() if c in split.per_task]


def build(out: Path) -> None:
    for company, split in [*pairs(), CROSSING]:
        folder = out / company / split
        shutil.rmtree(folder, ignore_errors=True)
        make = load(company)
        cases, answers = (
            make.build_crossing(folder / "systems") if (company, split) == CROSSING else make.build(split, folder / "systems")
        )
        dump_jsonl(cases, folder / "cases.jsonl")
        dump_jsonl(answers, folder / "answers.jsonl")
        print(f"built {company}/{split}: {len(cases)} cases")


def _read(out: Path, company: str, split: str):
    folder = out / company / split
    return load_cases(folder / "cases.jsonl"), load_answers(folder / "answers.jsonl")


def check(out: Path) -> int:
    problems: list[str] = []
    prints, total = {}, 0
    for company in NAMES:
        splits = [s for c, s in pairs() if c == company]
        groups = {s: _read(out, company, s) for s in splits}
        problems += audit.unseen_rule(company, splits) + [f"{company} {x}" for x in audit.leaks(groups)]
        for split, (cases, answers) in groups.items():
            total += len(cases)
            problems += audit.disagreements(company, out / company / split / "systems", cases, answers)
            problems += audit.missing_facts(cases, answers)
            prints[f"{company}/{split}"] = fingerprint(out / company / split)
        for name in ("cases.jsonl", "answers.jsonl"):
            if (EXAMS / company / name).read_bytes() != (out / company / "exam" / name).read_bytes():
                problems.append(f"exams/{company}/{name} is not what the generator produces")
    folder = out / "/".join(CROSSING)
    cases, answers = _read(out, *CROSSING)
    total += len(cases)
    problems += audit.disagreements(CROSSING[0], folder / "systems", cases, answers) + audit.missing_facts(cases, answers)
    prints["/".join(CROSSING)] = fingerprint(folder)
    problems += differences(LOCK, prints)
    for p in problems[:20]:
        print("FAIL", p)
    print(f"{total} cases checked, {len(problems)} problems")
    return 1 if problems else 0


def lock(out: Path) -> None:
    for company in NAMES:
        for name in ("cases.jsonl", "answers.jsonl"):
            (EXAMS / company).mkdir(parents=True, exist_ok=True)
            shutil.copyfile(out / company / "exam" / name, EXAMS / company / name)
    write_lock(LOCK, {f"{c}/{s}": fingerprint(out / c / s) for c, s in [*pairs(), CROSSING]})
    write_schemas(ROOT / "contracts")
    print(f"locked {len(pairs()) + 1} sets in {LOCK.relative_to(ROOT)}")


def stats(out: Path) -> None:
    print("| Company | Task | Exam cases | Hinglish | Unseen wording | Best constant reply |\n|---|---|---|---|---|---|")
    for company in NAMES:
        cases, answers = _read(out, company, "exam")
        floor = audit.best_constant(cases, answers)
        for task, share in floor.items():
            mine = [(c, a) for c, a in zip(cases, answers, strict=True) if c.task_type == task]
            hi = sum(c.language == "hinglish" for c, _ in mine) / len(mine)
            new = sum(a.phrasing == "exam_only" for _, a in mine) / len(mine)
            print(f"| {load(company).TITLE} | {task.replace('_', ' ')} | {len(mine)} | {hi:.0%} | {new:.0%} | {share:.0%} |")
        print(f"<!-- {company}: {dict(Counter(a.decision.value for a in answers))} -->")


def discover(out: Path, company: str) -> int:
    from niyukti.discovery import discover as look
    from niyukti.discovery import score
    from niyukti.discovery.report import markdown

    found = look(out / company / "rollout" / "systems")
    s = score(found, company)
    for i, q in enumerate(found.questions, 1):
        print(f"{i:2}. {q.ask}\n    {q.because}" + (f"\n    My guess: {q.guess}" if q.guess else ""))
    traps = len(s.asked) + len(s.missed)
    print(f"\n{s.fields_right}/{s.fields} fields, {len(s.asked)}/{traps} traps, {len(s.extra)} other questions")
    if s.fields:  # only Devdar has a marked field list so far
        report = ROOT / "docs" / f"discovery-{company}.md"
        report.parent.mkdir(exist_ok=True)
        report.write_text(markdown(found, company, load(company).TITLE), "utf-8")
        print(f"wrote {report.relative_to(ROOT)}")
    return 0


def search(out: Path, how: str) -> int:
    """How often each way of searching shows the agent the clause that decides the case."""
    from niyukti.search import Index, database
    from niyukti.search.evaluate import evaluate
    from niyukti.search.index import bge_small

    print("| Company | What the agent reads | Has the deciding clause | Words to read |\n|---|---|---|---|")
    with database() as url:
        index = Index(url, None if how == "words" else bge_small())
        for company in NAMES:
            pairs_ = list(zip(*_read(out, company, "exam"), strict=True))
            for f in evaluate(index, company, out / company / "exam" / "systems", pairs_, how):
                print(f"| {load(company).TITLE} | {f.way} | {f.complete / f.cases:.0%} of {f.cases} | {f.words} |")
        index.close()
    return 0


def _model(a: argparse.Namespace):
    from niyukti.agent.model import Remembered, from_settings

    if a.replay and not a.model:
        return Remembered(a.replay)
    model = from_settings(a.model, a.url)
    return Remembered(a.replay, model) if a.replay else model


def work(a: argparse.Namespace) -> int:
    """One case, step by step, with a live model or a recording."""
    from niyukti.agent.bench import posted

    cases, _ = _read(a.data, "devdar", a.split)
    case = next((c for c in cases if c.case_id == a.case), cases[0])
    with posted("devdar", a.data / "devdar" / a.split, cases, _model(a)) as agent:
        s = agent.work(case)
    print(
        f"{case.case_id}, received {case.received_at:%d %b %Y %H:%M} from {case.sender}\n  {' '.join(case.request.split())}\n"
    )
    print("facts    ", s["facts"])
    print("opened   ", ", ".join(s["evidence"]["calls"]))
    print("version  ", s["basis"], "->", ", ".join(dict.fromkeys(c["document"] for c in s["clauses"])))
    for x in s["sums"]:
        print("sum      ", f"{x['what']}: {x['formula']} = {x['result']}")
    for c in s["reply"].get("checks", []):
        print("check    ", f"{c['clause']}: {c['finding']}" + ("  <- decides" if c["decides"] else ""))
    print("outcome  ", {k: v for k, v in s["outcome"].items() if k != "result"})
    return 0


def score(a: argparse.Namespace) -> int:
    import json

    from niyukti.agent.bench import posted, summary
    from niyukti.agent.bench import score as run
    from niyukti.agent.briefing import Briefing

    folder = a.data / "devdar" / a.split
    cases, answers = _read(a.data, "devdar", a.split)
    pairs_ = list(zip(cases, answers, strict=True))[: a.limit]
    told = Briefing() if a.no_briefing else None
    with posted("devdar", folder, cases, _model(a), told, a.plain) as agent:
        rows = run(agent, pairs_, a.keep, a.workers)
    print(json.dumps(summary(rows), indent=2))
    return 0


def console(a: argparse.Namespace) -> int:
    """The screens, with a live agent behind them. Open web/ once with npm run build, or use its dev server."""
    import tempfile

    import uvicorn
    from langgraph.checkpoint.postgres import PostgresSaver

    from niyukti.agent.bench import first_days
    from niyukti.agent.graph import Agent, kinds
    from niyukti.agent.toolbox import Direct
    from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk
    from niyukti.console import create_app
    from niyukti.gate import Gate, Level, Principal
    from niyukti.gate.trust import Trust
    from niyukti.search import Index, database

    folder, (cases, _) = a.data / "devdar" / a.split, _read(a.data, "devdar", a.split)
    rule = Principal("promotion-rule", frozenset({"devdar:manage"}))
    with database() as url, tempfile.TemporaryDirectory() as work, PostgresSaver.from_conn_string(url) as saved:
        saved.setup()
        gate = Gate("devdar", DevdarDesk(folder / "systems", Path(work), Index(url)), TOOLKIT, cases)
        for kind in kinds("devdar"):
            gate.set_level(rule, "agent", kind, Level.ACT_WITH_APPROVAL, "so that you can approve something")
        box = Direct(gate, Principal("agent", frozenset({"devdar:read", "devdar:write"})))
        agent = Agent(box, _model(a), first_days("devdar", folder / "systems"), kinds("devdar"), saved)
        print(f"open http://127.0.0.1:{a.port}")
        app = create_app(gate, agent, Trust(gate, rule), cases, ROOT / "web" / "out")
        uvicorn.run(app, port=a.port, log_level="warning")
    return 0


def desk(out: Path, split: str, port: int) -> int:
    """Devdar's tools behind the gate, with three sign-ins made for this run."""
    import uvicorn

    from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk
    from niyukti.gate import Gate
    from niyukti.gate.server import create_app
    from niyukti.gate.signin import Client, Issuer
    from niyukti.search import Index, database

    folder, work, url = out / "devdar" / split, out / "desk" / "devdar" / split, f"http://127.0.0.1:{port}"
    people = {"agent": {"read", "write"}, "reviewer": {"read", "approve"}, "supervisor": {"read", "manage"}}
    made = [Client.new(name, {f"devdar:{x}" for x in scopes}) for name, scopes in people.items()]
    print(f"tools at {url}/mcp, sign in at {url}/token")
    for client, secret in made:
        print(f"  {client.name:<10} {secret}")
    with database() as address:
        systems = DevdarDesk(folder / "systems", work, Index(address))
        gate = Gate("devdar", systems, TOOLKIT, load_cases(folder / "cases.jsonl"), work / "gate.db")
        uvicorn.run(create_app(gate, Issuer(url, f"{url}/mcp", [c for c, _ in made])), port=port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="niyukti", description=__doc__)
    commands = ["build", "check", "lock", "stats", "serve", "discover", "desk", "search", "work", "score", "console"]
    p.add_argument("command", choices=commands)
    p.add_argument("company", nargs="?", default="devdar", choices=NAMES, help="for discover")
    p.add_argument("--data", type=Path, default=DATA)
    p.add_argument("--split", default="dev", help="which set of cases, and whose systems")
    p.add_argument("--port", type=int, default=8080)
    p.add_argument(
        "--how", default="words", choices=["words", "meaning", "both"], help="for search; the last two need [meaning]"
    )
    p.add_argument("--case", help="for work: a case number")
    p.add_argument("--model", default="", help="such as qwen3.5:4b; the address comes from --url or NIYUKTI_MODEL_URL")
    p.add_argument("--url", default="")
    p.add_argument("--replay", type=Path, help="a file of recorded replies: read from it, and add to it if there is a model")
    p.add_argument("--keep", type=Path, help="for score: a file of marked cases, so a stopped run can continue")
    p.add_argument("--limit", type=int)
    p.add_argument("--workers", type=int, default=1)
    p.add_argument("--plain", action="store_true", help="for score: the simple tool loop, to compare with")
    p.add_argument("--no-briefing", action="store_true", help="for score: an agent that never asked the customer anything")
    a = p.parse_args(argv)
    if a.command == "serve":
        import uvicorn

        from niyukti.servers import create_app

        uvicorn.run(create_app(a.data, a.split), port=a.port)
        return 0
    if a.command == "discover":
        return discover(a.data, a.company)
    if a.command == "desk":
        return desk(a.data, a.split, a.port)
    if a.command == "check":
        return check(a.data)
    if a.command == "search":
        return search(a.data, a.how)
    if a.command in ("work", "score", "console"):
        return {"work": work, "score": score, "console": console}[a.command](a)
    {"build": build, "lock": lock, "stats": stats}[a.command](a.data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
