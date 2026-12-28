"""The last seat: a self-checking exercise from the Software Architecture Field Guide.

Run it with Python 3.9 or later. It needs no packages, network or account, and it
deletes its temporary database when it finishes.

    python3 last_seat_lab.py              both versions
    python3 last_seat_lab.py unsafe       the version that sells one seat twice
    python3 last_seat_lab.py safe         the corrected version
    python3 last_seat_lab.py safe --seats 2 --students Sam,Jo,Al

Each student gets a separate database connection, like a separate web request.
The lab holds every request right after it reads, until the others have read too.
That forces the worst timing, so a wrong fix cannot pass by luck.

The unsafe version is wrong on purpose. This is a lab, not a web server.
"""
import argparse
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from pathlib import Path
import sqlite3
from tempfile import TemporaryDirectory
from threading import Barrier, BrokenBarrierError

HOLD_SECONDS = 1  # how long a request waits for the others to finish reading

SCHEMA = """
CREATE TABLE classes (
    id TEXT PRIMARY KEY,
    seats_left INTEGER NOT NULL CHECK(seats_left >= 0)
);
CREATE TABLE bookings (
    id INTEGER PRIMARY KEY,
    student TEXT NOT NULL,
    request_id TEXT NOT NULL,
    class_id TEXT NOT NULL REFERENCES classes(id),
    UNIQUE(student, request_id),
    UNIQUE(student, class_id)
);
"""


class HeldCursor(sqlite3.Cursor):
    """After each SELECT, wait for the other requests to catch up.

    Code that decides from an unprotected read will find that everyone has read the
    same old value. Code that locks before reading keeps the others out, so the wait
    ends after HOLD_SECONDS and the request carries on.
    """

    def execute(self, sql, *args):
        result = super().execute(sql, *args)
        gate = self.connection.gate
        if gate is not None and sql.lstrip().upper().startswith("SELECT"):
            try:
                gate.wait(timeout=HOLD_SECONDS)
            except BrokenBarrierError:
                pass
        return result


class Connection(sqlite3.Connection):
    gate = None

    def cursor(self, factory=HeldCursor):
        return super().cursor(factory)

    def execute(self, sql, *args):
        return self.cursor().execute(sql, *args)  # the built-in shortcut skips HeldCursor


def connect(path, gate=None):
    db = sqlite3.connect(path, isolation_level=None, timeout=10, factory=Connection)
    db.execute("PRAGMA foreign_keys = ON")
    db.gate = gate
    return db


def unsafe(db, student, key, course):
    """Every student reads the same count before anyone writes, then trusts it."""
    count = db.execute("SELECT seats_left FROM classes WHERE id=?", (course,)).fetchone()[0]
    if count <= 0:
        return "class full", None
    # A transaction around the writes alone cannot repair the stale decision.
    db.execute("BEGIN IMMEDIATE")
    try:
        db.execute("UPDATE classes SET seats_left=? WHERE id=?", (count - 1, course))
        booking = db.execute(
            "INSERT INTO bookings(student,request_id,class_id) VALUES(?,?,?)",
            (student, key, course),
        ).lastrowid
        db.commit()
        return "booked", booking
    except Exception:
        db.rollback()
        raise


def safe(db, student, key, course, inject_failure=False):
    """Serialize writers in SQLite and make the seat claim conditional.

    A production server would establish identity before this function, validate
    the class ID and bind all relevant request fields to the request key. This
    exercise persists successful receipts only. Unsuccessful attempts can retry.
    """
    db.execute("BEGIN IMMEDIATE")
    try:
        previous = db.execute(
            "SELECT id,class_id FROM bookings WHERE student=? AND request_id=?",
            (student, key),
        ).fetchone()
        if previous:
            db.rollback()
            if previous[1] != course:
                return "key conflict", None
            return "replayed", previous[0]
        already = db.execute(
            "SELECT id FROM bookings WHERE student=? AND class_id=?", (student, course)
        ).fetchone()
        if already:
            db.rollback()
            return "already enrolled", already[0]
        claim = db.execute(
            "UPDATE classes SET seats_left=seats_left-1 WHERE id=? AND seats_left>0",
            (course,),
        )
        if claim.rowcount != 1:
            exists = db.execute("SELECT 1 FROM classes WHERE id=?", (course,)).fetchone()
            db.rollback()
            return ("class full" if exists else "no such class"), None
        if inject_failure:
            raise InterruptedError("simulated interruption after seat claim")
        booking = db.execute(
            "INSERT INTO bookings(student,request_id,class_id) VALUES(?,?,?)",
            (student, key, course),
        ).lastrowid
        db.commit()
        return "booked", booking
    except Exception:
        db.rollback()
        raise


def state(db, course):
    return db.execute(
        "SELECT seats_left,(SELECT COUNT(*) FROM bookings WHERE class_id=?) "
        "FROM classes WHERE id=?", (course, course)
    ).fetchone()


def check(condition, explanation):
    if not condition:
        raise AssertionError(explanation)


def experiment(mode, path, seats, people):
    with closing(connect(path)) as db:
        db.executescript(SCHEMA)
        db.execute("INSERT INTO classes VALUES ('pottery', ?), ('drawing', 1)", (seats,))
    gate = Barrier(len(people))
    action = unsafe if mode == "unsafe" else safe

    def request(person):
        with closing(connect(path, gate)) as db:
            return action(db, person, "attempt-1", "pottery")

    with ThreadPoolExecutor(max_workers=len(people)) as pool:
        results = dict(zip(people, pool.map(request, people)))
    print("\n" + mode.upper())
    for person, (outcome, booking) in results.items():
        print(f"  {person}: {outcome}" + (f", receipt {booking}" if booking else ""))
    with closing(connect(path)) as db:
        left, booked = state(db, "pottery")
        print(f"  Class size {seats}. Confirmed bookings {booked}. Seats left {left}.")
        if mode == "unsafe":
            check((left, booked) == (seats - 1, len(people)), "The intended bug was not reproduced.")
            print(f"  EXPECTED VIOLATION: {booked} people were promised {seats} seat{'s' * (seats > 1)}.")
            return
        check((left, booked) == (0, seats), "Confirmed bookings must match the class size.")
        check(sorted(outcome for outcome, _ in results.values())
              == ["booked"] * seats + ["class full"] * (len(people) - seats),
              "Every student needs a booking or a clear refusal.")
        winner = next(name for name, result in results.items() if result[0] == "booked")
        original = results[winner][1]
        check(safe(db, winner, "attempt-1", "pottery") == ("replayed", original),
              "Retry after a lost response must return the original receipt.")
        check(safe(db, winner, "attempt-1", "drawing") == ("key conflict", None),
              "A reused key for different input must fail.")
        check(safe(db, winner, "attempt-2", "pottery") == ("already enrolled", original),
              "A second key must not create a second booking.")
        check(safe(db, winner, "attempt-3", "sculpture") == ("no such class", None),
              "A missing class must not be reported as full.")
        try:
            safe(db, winner, "attempt-4", "drawing", inject_failure=True)
        except InterruptedError:
            pass
        else:
            raise AssertionError("Failure injection never ran.")
        check(state(db, "drawing") == (1, 0), "An interrupted booking must give the seat back.")
        check(state(db, "pottery") == (0, seats), "Retries changed the booked class.")
        print("  PASS: overlap, lost reply, changed input, second key, missing class and rollback.")


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("mode", nargs="?", default="both", choices=("both", "unsafe", "safe"))
    parser.add_argument("--seats", type=int, default=1, help="class size (default: 1)")
    parser.add_argument("--students", default="Sam,Jo", help="names separated by commas (default: Sam,Jo)")
    args = parser.parse_args()
    people = [name.strip() for name in args.students.split(",") if name.strip()]
    if len(set(people)) != len(people):
        parser.error("each student needs a different name")
    if not 1 <= args.seats < len(people):
        parser.error("use at least one seat, and more students than seats")
    with TemporaryDirectory(prefix="last-seat-") as folder:
        for name in (("unsafe", "safe") if args.mode == "both" else (args.mode,)):
            experiment(name, Path(folder) / (name + ".sqlite"), args.seats, people)


if __name__ == "__main__":
    main()
