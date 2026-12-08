"""Local SQLite memory, audit events and transactional spending ledger."""
from contextlib import contextmanager
import sqlite3

from .checks import dumps, must, parse


class State:
    def __init__(self, path):
        must(not path.is_symlink() and (not path.exists() or path.is_file()), "Unsafe database path")
        self.db = sqlite3.connect(path, timeout=15, isolation_level=None)
        self.db.row_factory = sqlite3.Row
        self.db.executescript("""
        CREATE TABLE IF NOT EXISTS events (
          seq INTEGER PRIMARY KEY, ts TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
          run TEXT NOT NULL, kind TEXT NOT NULL, data TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS usage (
          ticket INTEGER PRIMARY KEY, run TEXT NOT NULL, provider TEXT NOT NULL,
          day TEXT NOT NULL, reserved INTEGER NOT NULL, charged INTEGER,
          input_tokens INTEGER, output_tokens INTEGER
        );
        CREATE TABLE IF NOT EXISTS staged (
          run TEXT PRIMARY KEY, mode TEXT NOT NULL, target TEXT NOT NULL, base TEXT NOT NULL,
          result TEXT NOT NULL, cases TEXT NOT NULL, lesson TEXT NOT NULL, applied INTEGER DEFAULT 0
        );
        """)

    @contextmanager
    def transaction(self):
        self.db.execute("BEGIN IMMEDIATE")
        try:
            yield
        except BaseException:
            self.db.execute("ROLLBACK")
            raise
        else:
            self.db.execute("COMMIT")

    def event(self, run, kind, **data):
        self.db.execute("INSERT INTO events(run,kind,data) VALUES (?,?,?)", (run, kind, dumps(data)))

    def events(self, run):
        q = "SELECT * FROM events WHERE run=? ORDER BY seq" if run else "SELECT * FROM events ORDER BY seq"
        for row in self.db.execute(q, (run,) if run else ()):
            yield {**dict(row), "data": parse(row["data"])}

    def reserve(self, run, provider, day, ceiling, run_cap, day_cap):
        with self.transaction():
            query = "SELECT coalesce(sum(coalesce(charged,reserved)),0) FROM usage WHERE "
            used = self.db.execute(query+"run=?", (run,)).fetchone()[0]
            daily = self.db.execute(query+"day=?", (day,)).fetchone()[0]
            must(used+ceiling <= run_cap, "Run budget would be exceeded before the call")
            must(daily+ceiling <= day_cap, "UTC daily budget would be exceeded before the call")
            ticket = self.db.execute(
                "INSERT INTO usage(run,provider,day,reserved) VALUES (?,?,?,?)",
                (run, provider, day, ceiling)).lastrowid
            self.event(run, "reserved", provider=provider, ticket=ticket, micro_usd=ceiling, utc_day=day)
        return ticket

    def settle(self, ticket, charge, inputs, outputs):
        with self.transaction():
            row = self.db.execute("SELECT * FROM usage WHERE ticket=?", (ticket,)).fetchone()
            must(row is not None and row["charged"] is None, "Missing or settled ticket")
            self.db.execute(
                "UPDATE usage SET charged=?,input_tokens=?,output_tokens=? WHERE ticket=?",
                (charge, inputs, outputs, ticket))
            self.event(row["run"], "usage", ticket=ticket, provider=row["provider"],
                       micro_usd=charge, input_tokens=inputs, output_tokens=outputs)

    def stage(self, run, mode, target, original, result, rules, lesson):
        self.db.execute("INSERT INTO staged(run,mode,target,base,result,cases,lesson) VALUES (?,?,?,?,?,?,?)",
                        (run, mode, target, original, result, dumps(rules), dumps(lesson)))

    def staged(self, run):
        item = self.db.execute("SELECT * FROM staged WHERE run=?", (run,)).fetchone()
        must(item is not None, "No verified candidate for this run")
        return item

    def lessons(self, mode, target):
        rows = self.db.execute(
            "SELECT run,lesson FROM staged WHERE mode=? AND target=? AND applied=1 ORDER BY rowid DESC LIMIT 5",
            (mode, target))
        return [{"run": row["run"], **parse(row["lesson"])} for row in rows]
