import json

from niyukti.cli import EXAMS, LOCK
from niyukti.companies import NAMES
from niyukti.contract import dump_jsonl
from niyukti.lock import differences, fingerprint


def test_published_exam_is_exactly_what_the_generator_makes(exams, tmp_path):
    for name in NAMES:
        _, cases, answers = exams[name]
        dump_jsonl(cases, tmp_path / "cases.jsonl")
        dump_jsonl(answers, tmp_path / "answers.jsonl")
        for f in ("cases.jsonl", "answers.jsonl"):
            assert (EXAMS / name / f).read_bytes() == (tmp_path / f).read_bytes()


def test_lock_notices_one_changed_answer(tmp_path):
    folder = tmp_path / "x"
    (folder / "systems").mkdir(parents=True)
    (folder / "systems" / "a.csv").write_text("1,2\n")
    (folder / "cases.jsonl").write_text("{}\n")
    (folder / "answers.jsonl").write_text('{"decision":"approve"}\n')
    lock = tmp_path / "LOCK.json"
    lock.write_text(json.dumps({"splits": {"x": fingerprint(folder)}}))
    assert differences(lock, {"x": fingerprint(folder)}) == []
    (folder / "answers.jsonl").write_text('{"decision":"reject"}\n')
    assert differences(lock, {"x": fingerprint(folder)}) == ["x: answers_sha256 changed"]


def test_every_split_is_locked():
    splits = json.loads(LOCK.read_text())["splits"]
    assert len(splits) == 11 and "devdar/crossing" in splits and "thar/train" not in splits and "thar/dev" not in splits
