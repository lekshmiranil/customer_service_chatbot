import os
import sqlite3
import sys
import tempfile
from datetime import datetime, timedelta, timezone

from src.multilingual import bridge

UTC = timezone.utc
failures = []


def check(name, actual, expected):
    status = "PASS" if actual == expected else "FAIL"
    print(f"{status}: {name} (got {actual!r}, expected {expected!r})")
    if actual != expected:
        failures.append(name)


def ended_session(db, customer, start):
    """A short conversation that is closed by inactivity. Returns the first and second turn results."""
    first = bridge.handle_turn("", customer, "where is my order ORD-12345", now=start, db_path=db)
    second = bridge.handle_turn(first["session_id"], customer, "and the refund?",
                                now=start + timedelta(minutes=1), db_path=db)
    bridge.sweep(now=start + timedelta(minutes=45), db_path=db)
    return first, second


def visit(db, customer, when, code=""):
    return bridge.handle_turn("", customer, "hello", now=when, db_path=db, restore_code=code)["status"]


t0 = datetime(2026, 11, 2, 10, 0, tzinfo=UTC)
later = t0 + timedelta(hours=2)

db = os.path.join(tempfile.mkdtemp(), "sessions.db")
first, second = ended_session(db, "custA", t0)
code = first["restore_code"]
check("a restore code is issued", len(code) >= 8, True)
check("the code is issued only once", second["restore_code"], "")
stored = [r[0] for r in sqlite3.connect(db).execute("SELECT restore_code_hash FROM sessions")]
check("the code is not stored in plain text", any(code in value for value in stored), False)
check("customer id alone does not restore", visit(db, "custA", later), "new")
check("a wrong code does not restore", visit(db, "custA", later + timedelta(minutes=1), "WRONG123"), "new")
check("another customer cannot use the code", visit(db, "custB", later + timedelta(minutes=2), code), "new")
check("the right code restores", visit(db, "custA", later + timedelta(minutes=3), code), "restored")

db2 = os.path.join(tempfile.mkdtemp(), "sessions.db")
first2, _ = ended_session(db2, "custC", t0)
for i in range(5):
    visit(db2, "custC", later + timedelta(minutes=i), "BADCODE" + str(i))
check("five wrong codes lock restoring", visit(db2, "custC", later + timedelta(minutes=6), first2["restore_code"]), "new")
check("restoring works again after the lockout", visit(db2, "custC", later + timedelta(minutes=40), first2["restore_code"]), "restored")

print()
if failures:
    print(f"{len(failures)} check(s) failed: {failures}")
    sys.exit(1)
print("All restore-code checks passed.")