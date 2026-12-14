import json
import os
import sys
import tempfile
from pathlib import Path

from src.pipeline import evaluator, ingestion
from src.pipeline.scheduler import RETRY_DELAYS, _quarantine_rejected_documents

failures = []


def check(name, actual, expected):
    status = "PASS" if actual == expected else "FAIL"
    print(f"{status}: {name} (got {actual!r}, expected {expected!r})")
    if actual != expected:
        failures.append(name)


class Doc:
    def __init__(self, text):
        self.page_content = text


previous = os.environ.get("DRY_RUN_LLM")
os.environ["DRY_RUN_LLM"] = "false"
check("no sources fails grounding outside dry run", evaluator._check_grounding("lifetime access yes", None)[0], False)
os.environ["DRY_RUN_LLM"] = "true"
check("dry-run mock chains still pass", evaluator._check_grounding("lifetime access yes", None)[0], True)
os.environ["DRY_RUN_LLM"] = "false"
docs = [Doc("The bootcamp includes lifetime access to all course material.")]
check("an answer supported by its source passes", evaluator._check_grounding("lifetime access to course material", docs)[0], True)
check("an unrelated answer fails", evaluator._check_grounding("The moon is made of green cheese", docs)[0], False)
check("an empty source list fails", evaluator._check_grounding("lifetime access", [])[0], False)
if previous is None:
    os.environ.pop("DRY_RUN_LLM", None)
else:
    os.environ["DRY_RUN_LLM"] = previous

tmp = Path(tempfile.mkdtemp())
raw, quarantine = tmp / "raw", tmp / "quarantine"
raw.mkdir()
(raw / "new_doc.txt").write_text("Some new knowledge base text.", encoding="utf-8")
ingestion.RAW_DATA_DIR = raw
ingestion.QUARANTINE_DIR = quarantine
ingestion.QUARANTINE_LOG_PATH = quarantine / "quarantine_log.jsonl"
staged = [type("Staged", (), {"name": "new_doc.txt"})()]

_quarantine_rejected_documents(staged, 0)
check("an early rejection leaves the file for the retry", (raw / "new_doc.txt").exists(), True)
_quarantine_rejected_documents(staged, len(RETRY_DELAYS))
check("the final rejection removes it from raw", (raw / "new_doc.txt").exists(), False)
check("the final rejection moves it to quarantine", (quarantine / "new_doc.txt").exists(), True)
log = [json.loads(line) for line in (quarantine / "quarantine_log.jsonl").read_text(encoding="utf-8").splitlines()]
check("the reason is recorded", "quality gate" in log[0]["reason"], True)

print()
if failures:
    print(f"{len(failures)} check(s) failed: {failures}")
    sys.exit(1)
print("All pipeline follow-up checks passed.")