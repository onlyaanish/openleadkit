#!/usr/bin/env python3
"""Local-first, consent-aware lead management. No network access."""
from __future__ import annotations
import argparse
import csv
import datetime as dt
import json
import re
import sqlite3
import sys
from pathlib import Path

VERSION = "0.1.0"
SCHEMA = """
CREATE TABLE IF NOT EXISTS leads (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL,
    email TEXT UNIQUE,
    phone TEXT UNIQUE,
    consent TEXT NOT NULL DEFAULT 'unknown'
        CHECK(consent IN ('unknown','granted','withdrawn')),
    consent_source TEXT,
    consent_at TEXT,
    follow_up TEXT,
    created_at TEXT NOT NULL,
    CHECK(email IS NOT NULL OR phone IS NOT NULL)
);
CREATE TABLE IF NOT EXISTS consent_events (
    id INTEGER PRIMARY KEY,
    lead_id INTEGER NOT NULL REFERENCES leads(id) ON DELETE CASCADE,
    state TEXT NOT NULL CHECK(state IN ('granted','withdrawn')),
    source TEXT NOT NULL,
    recorded_at TEXT NOT NULL
);
"""

def now() -> str:
    return dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds")

def connect(path: str | Path) -> sqlite3.Connection:
    conn = sqlite3.connect(path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    conn.executescript(SCHEMA)
    return conn

def normalize_email(value: str) -> str | None:
    value = value.strip().lower()
    if not value:
        return None
    if len(value) > 254 or not re.fullmatch(r"[^\s@]+@[^\s@]+\.[^\s@]+", value):
        raise ValueError("invalid email")
    return value

def normalize_phone(value: str) -> str | None:
    value = value.strip()
    if not value:
        return None
    value = re.sub(r"[\s().-]", "", value)
    if not re.fullmatch(r"\+[1-9]\d{7,14}", value):
        raise ValueError("phone must use international +countrycode format")
    return value

def parse_date(value: str) -> str:
    parsed = dt.date.fromisoformat(value)
    if parsed.isoformat() != value:
        raise ValueError("date must be YYYY-MM-DD")
    return value

def import_csv(conn: sqlite3.Connection, path: str | Path) -> dict:
    """Insert contacts; never infer consent or overwrite existing contact data."""
    stats = {"inserted": 0, "duplicates": 0, "rejected": 0, "errors": []}
    with open(path, encoding="utf-8-sig", newline="") as file:
        reader = csv.DictReader(file)
        if reader.fieldnames is None or "name" not in reader.fieldnames or not ({"email", "phone"} & set(reader.fieldnames)):
            raise ValueError("CSV needs name and at least one email or phone column")
        with conn:
            for line, row in enumerate(reader, start=2):
                try:
                    name = (row.get("name") or "").strip()
                    if not name or len(name) > 200:
                        raise ValueError("name must contain 1–200 characters")
                    email = normalize_email(row.get("email") or "")
                    phone = normalize_phone(row.get("phone") or "")
                    if not email and not phone:
                        raise ValueError("email or phone required")
                    matches = conn.execute(
                        "SELECT * FROM leads WHERE email = ? OR phone = ?", (email, phone)
                    ).fetchall()
                    if matches:
                        if len(matches) > 1 or (
                            (email and matches[0]["email"] and email != matches[0]["email"]) or
                            (phone and matches[0]["phone"] and phone != matches[0]["phone"])
                        ):
                            raise ValueError("conflicting identifiers; review manually")
                        stats["duplicates"] += 1
                        continue
                    conn.execute(
                        "INSERT INTO leads(name,email,phone,created_at) VALUES(?,?,?,?)",
                        (name, email, phone, now())
                    )
                    stats["inserted"] += 1
                except ValueError as exc:
                    stats["rejected"] += 1
                    stats["errors"].append({"row": line, "reason": str(exc)})
    return stats

def get_lead(conn, lead_id):
    lead = conn.execute("SELECT * FROM leads WHERE id=?", (lead_id,)).fetchone()
    if lead is None:
        raise ValueError(f"lead {lead_id} not found")
    return lead

def record_consent(conn, lead_id: int, state: str, source: str) -> None:
    get_lead(conn, lead_id)
    source = source.strip()
    if state not in {"granted", "withdrawn"} or not source or len(source) > 300:
        raise ValueError("valid consent state and a 1–300 character source are required")
    timestamp = now()
    with conn:
        conn.execute(
            "UPDATE leads SET consent=?, consent_source=?, consent_at=?, "
            "follow_up=CASE WHEN ?='withdrawn' THEN NULL ELSE follow_up END WHERE id=?",
            (state, source, timestamp, state, lead_id)
        )
        conn.execute(
            "INSERT INTO consent_events(lead_id,state,source,recorded_at) VALUES(?,?,?,?)",
            (lead_id, state, source, timestamp)
        )

def schedule(conn, lead_id: int, date: str) -> None:
    date = parse_date(date)
    with conn:
        changed = conn.execute(
            "UPDATE leads SET follow_up=? WHERE id=? AND consent='granted'", (date, lead_id)
        ).rowcount
        if not changed:
            get_lead(conn, lead_id)
            raise ValueError("follow-up requires explicitly recorded consent")

def due(conn, date: str) -> list[dict]:
    date = parse_date(date)
    return [dict(row) for row in conn.execute(
        "SELECT id,name,email,phone,follow_up FROM leads "
        "WHERE consent='granted' AND follow_up<=? ORDER BY follow_up,id", (date,)
    )]

def summary(conn, date: str) -> dict:
    date = parse_date(date)
    stats = {"total": 0, "unknown": 0, "granted": 0, "withdrawn": 0, "due": len(due(conn, date))}
    for row in conn.execute("SELECT consent,COUNT(*) AS count FROM leads GROUP BY consent"):
        stats[row["consent"]] = row["count"]
        stats["total"] += row["count"]
    return stats

def erase(conn, lead_id: int) -> None:
    with conn:
        if not conn.execute("DELETE FROM leads WHERE id=?", (lead_id,)).rowcount:
            raise ValueError(f"lead {lead_id} not found")

def cli(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=VERSION)
    parser.add_argument("--db", default="leads.sqlite3", help="Local SQLite database file")
    sp = parser.add_subparsers(dest="command", required=True)
    p = sp.add_parser("import", help="Import a CSV; contacts start with unknown consent")
    p.add_argument("csv")
    sp.add_parser("list", help="List local contacts")
    for state, name in [("granted","grant"), ("withdrawn","withdraw")]:
        p = sp.add_parser(name, help=f"Record consent as {state}")
        p.add_argument("id", type=int)
        p.add_argument("--source", required=True, help="Brief factual record of consent or withdrawal")
    p = sp.add_parser("schedule", help="Schedule a follow-up for an opted-in contact")
    p.add_argument("id", type=int)
    p.add_argument("date")
    for command in ["due", "summary"]:
        p = sp.add_parser(command)
        p.add_argument("--date", default=dt.date.today().isoformat())
    p = sp.add_parser("erase", help="Permanently erase a contact and its consent history")
    p.add_argument("id", type=int)
    p.add_argument("--yes", action="store_true", required=True)
    args = parser.parse_args(argv)
    try:
        conn = connect(args.db)
        try:
            if args.command == "import":
                result = import_csv(conn, args.csv)
            elif args.command == "list":
                result = [dict(r) for r in conn.execute("SELECT * FROM leads ORDER BY id")]
            elif args.command in {"grant", "withdraw"}:
                record_consent(conn, args.id, "granted" if args.command=="grant" else "withdrawn", args.source)
                result = {"ok": True}
            elif args.command == "schedule":
                schedule(conn, args.id, args.date)
                result = {"ok": True}
            elif args.command == "due":
                result = due(conn, args.date)
            elif args.command == "summary":
                result = summary(conn, args.date)
            else:
                erase(conn, args.id)
                result = {"ok": True}
            print(json.dumps(result, ensure_ascii=False, indent=2))
        finally:
            conn.close()
    except (ValueError, OSError, csv.Error, sqlite3.Error) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0

if __name__ == "__main__":
    raise SystemExit(cli())
