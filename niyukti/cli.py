"""niyukti build | check | lock | stats | serve | discover | desk"""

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


def pairs() -> list[tuple[str, str]]:
    return [(c, s) for c in NAMES for s, split in SPLITS.items() if c in split.per_task]


def build(out: Path) -> None:
    for company, split in pairs():
        folder = out / company / split
        shutil.rmtree(folder, ignore_errors=True)
        cases, answers = load(company).build(split, folder / "systems")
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
    write_lock(LOCK, {f"{c}/{s}": fingerprint(out / c / s) for c, s in pairs()})
    write_schemas(ROOT / "contracts")
    print(f"locked {len(pairs())} splits in {LOCK.relative_to(ROOT)}")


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


def desk(out: Path, split: str, port: int) -> int:
    """Devdar's tools behind the gate, with three sign-ins made for this run."""
    import uvicorn

    from niyukti.companies.devdar.desk import TOOLKIT, DevdarDesk
    from niyukti.gate import Gate
    from niyukti.gate.server import create_app
    from niyukti.gate.signin import Client, Issuer

    folder, work, url = out / "devdar" / split, out / "desk" / "devdar" / split, f"http://127.0.0.1:{port}"
    gate = Gate("devdar", DevdarDesk(folder / "systems", work), TOOLKIT, load_cases(folder / "cases.jsonl"), work / "gate.db")
    people = {"agent": {"read", "write"}, "reviewer": {"read", "approve"}, "supervisor": {"read", "manage"}}
    made = [Client.new(name, {f"devdar:{x}" for x in scopes}) for name, scopes in people.items()]
    print(f"tools at {url}/mcp, sign in at {url}/token")
    for client, secret in made:
        print(f"  {client.name:<10} {secret}")
    uvicorn.run(create_app(gate, Issuer(url, f"{url}/mcp", [c for c, _ in made])), port=port, log_level="warning")
    return 0


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="niyukti", description=__doc__)
    p.add_argument("command", choices=["build", "check", "lock", "stats", "serve", "discover", "desk"])
    p.add_argument("company", nargs="?", default="devdar", choices=NAMES, help="for discover")
    p.add_argument("--data", type=Path, default=DATA)
    p.add_argument("--split", default="dev", help="which split's systems to serve")
    p.add_argument("--port", type=int, default=8080)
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
    {"build": build, "lock": lock, "stats": stats}[a.command](a.data)
    return 0


if __name__ == "__main__":
    sys.exit(main())
