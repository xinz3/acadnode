"""Import complete, normalized records snapshots. No portal access."""
import json
import re
import sqlite3
from contextlib import closing
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path


def text(value, label):
    if not isinstance(value, str) or not value.strip() or len(value) > 200:
        raise ValueError(f"Invalid {label}")
    return value.strip()


def count(value, label):
    if type(value) is int and 0 <= value <= 1000:
        return value
    if isinstance(value, str) and re.fullmatch(r"[0-9]{1,4}(?:\.[0-9]{1,2})?", value) and Decimal(value) <= 1000:
        n = Decimal(value)
        return int(n) if n == n.to_integral_value() else format(n.normalize(), "f")
    raise ValueError(f"Invalid {label}")


def gpa(value):
    if value is None:
        return None
    if not isinstance(value, str) or not re.fullmatch(r"[0-5](?:\.[0-9]{1,3})?", value):
        raise ValueError("GPA must be a decimal string on a 5-point scale, or null")
    try:
        if not 0 <= Decimal(value) <= 5:
            raise ValueError("GPA is outside the 5-point scale")
    except InvalidOperation as exc:
        raise ValueError("Invalid GPA") from exc
    return value


def normalize(raw):
    if not isinstance(raw, dict) or type(raw.get("version")) is not int or raw["version"] != 1:
        raise ValueError("Expected snapshot version 1")
    if raw.get("source") not in ("demo", "eservices_manual"):
        raise ValueError("Unknown snapshot source")
    checked = date.fromisoformat(raw["as_of"]).isoformat()
    earned = count(raw["credits_earned"], "credits earned")
    required = count(raw["credits_required"], "credits required")
    # Preserve reported CU totals; excess CU can exist. Never derive a GPA.
    terms = {}
    for term in raw["terms"]:
        key = text(term["start"], "term start")
        if not re.fullmatch(r"[0-9]{4}-[0-9]{2}", key) or not 1 <= int(key[5:]) <= 12 or key in terms:
            raise ValueError("Invalid or duplicate term; expected YYYY-MM")
        modules = {}
        for item in term["modules"]:
            code = text(item["code"], "module code").upper()
            if not re.fullmatch(r"[A-Z0-9-]{2,20}", code) or code in modules:
                raise ValueError("Invalid or duplicate module code within a term")
            modules[code] = dict(code=code, title=text(item["title"], "module title"),
                                 credits=count(item["credits"], "module credits"),
                                 grade=text(item["grade"], "grade") if item["grade"] is not None else None)
        terms[key] = dict(start=key, sgpa=gpa(term["sgpa"]), modules=[modules[k] for k in sorted(modules)])
        if term.get("cgpa") is not None:
            terms[key]["cgpa"] = gpa(term["cgpa"])
    if not terms:
        raise ValueError("A complete snapshot must contain at least one term")
    result = dict(version=1, source=raw["source"], as_of=checked, cgpa=gpa(raw["cgpa"]),
                  credits_earned=earned, credits_required=required, terms=[terms[k] for k in sorted(terms, reverse=True)])
    if 'enrollments' in raw:
        enrollments = {}
        for row in raw['enrollments']:
            start = text(row['start'], 'enrollment semester')
            code = text(row['code'], 'enrolled module code').upper()
            session = text(row['session'], 'enrollment session')
            key = (start, session, code)
            if (not re.fullmatch(r'[0-9]{4}-(?:0[1-9]|1[0-2])', start)
                    or not re.fullmatch(r'[A-Z0-9-]{2,20}', code) or key in enrollments):
                raise ValueError('Invalid or duplicate enrollment')
            enrollments[key] = dict(start=start, code=code, session=session,
                                    title=text(row['title'], 'course title'), credits=count(row['credits'], 'course credits'))
        result['enrollments'] = sorted(enrollments.values(), key=lambda r: (r['session'] != 'Regular', r['session'], r['code']))
        if 'credits_outstanding' in raw:
            outstanding = count(raw['credits_outstanding'], 'outstanding credits')
            if Decimal(earned) + Decimal(outstanding) + sum(Decimal(r['credits']) for r in enrollments.values()) != Decimal(required):
                raise ValueError('Enrollment credit totals do not reconcile')
            result['credits_outstanding'] = outstanding
    return result


class Records:
    def __init__(self, path):
        self.path = Path(path)

    def import_snapshot(self, raw):
        snapshot = normalize(raw)
        payload = json.dumps(snapshot, sort_keys=True, separators=(",", ":"))
        with closing(sqlite3.connect(str(self.path))) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS snapshots (
                id INTEGER PRIMARY KEY, source TEXT NOT NULL, as_of TEXT NOT NULL,
                payload TEXT NOT NULL UNIQUE, imported_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP)""")
            db.execute("BEGIN IMMEDIATE")
            sources = {r[0] for r in db.execute("SELECT DISTINCT source FROM snapshots")}
            if sources and sources != {snapshot["source"]}:
                raise ValueError("Use separate databases for demo and private records")
            latest = db.execute("SELECT payload FROM snapshots ORDER BY as_of DESC, id DESC LIMIT 1").fetchone()
            if latest:
                previous = json.loads(latest[0])
                if snapshot["as_of"] < previous["as_of"]:
                    raise ValueError("Snapshot is older than the current record")
                def attempts(data):
                    return {(t["start"], m["code"]) for t in data["terms"] for m in t["modules"]}
                if (attempts(previous) - attempts(snapshot) or
                    {t["start"] for t in previous["terms"]} - {t["start"] for t in snapshot["terms"]}):
                    raise ValueError("Snapshot would drop existing history; review the complete source record")
            return db.execute("INSERT OR IGNORE INTO snapshots(source,as_of,payload) VALUES (?,?,?)",
                              (snapshot["source"], snapshot["as_of"], payload)).rowcount == 1

    def latest(self):
        if not self.path.is_file():
            return None
        with closing(sqlite3.connect(self.path.resolve().as_uri() + "?mode=ro", uri=True)) as db:
            row = db.execute("SELECT payload, imported_at FROM snapshots ORDER BY as_of DESC, id DESC LIMIT 1").fetchone()
        if row is None:
            return None
        snapshot = json.loads(row[0])
        snapshot["imported_at_utc"] = row[1].replace(" ", "T") + "Z"
        snapshot["credits_remaining"] = count(str(max(Decimal(0), Decimal(snapshot["credits_required"]) - Decimal(snapshot["credits_earned"]))), "credits remaining")
        return snapshot
