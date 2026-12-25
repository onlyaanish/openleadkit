# OpenLeadKit

**Local-first, consent-aware contact management for small businesses.**

OpenLeadKit is a dependency-free Python command-line utility for organizing business contacts and tracking permission-based follow-ups. It runs offline with SQLite; no signup, API key, cloud service, tracking, or automatic messaging.

## Status

Early development (v0.1.0). This is an initial release, not an established or widely adopted project. Feedback, issues and contributions are welcome.

## Features

- CSV import with normalized emails, international phone numbers and duplicate detection
- Conflict detection when identifiers belong to different contacts
- Opt-in and withdrawal records with timestamps and a stated source
- Follow-up scheduling restricted to opted-in contacts; withdrawal clears the schedule
- Due-contact queue, aggregate summary and contact deletion
- Local SQLite storage; JSON CLI output suitable for scripts

## Quickstart

Requires Python 3.10+ (standard library only). Clone or download this repository and run from its root.

```sh
python openleadkit.py --db leads.sqlite3 import example.csv
python openleadkit.py --db leads.sqlite3 list
python openleadkit.py --db leads.sqlite3 summary
```

The example file contains fictional contacts. Imported contacts begin with **unknown** consent. Record consent only after a person actually gives it.

```sh
python openleadkit.py --db leads.sqlite3 grant 1 --source "Customer requested a callback in person"
python openleadkit.py --db leads.sqlite3 schedule 1 2027-01-15
python openleadkit.py --db leads.sqlite3 due --date 2027-01-15
python openleadkit.py --db leads.sqlite3 withdraw 1 --source "Customer opted out"
python openleadkit.py --db leads.sqlite3 erase 1 --yes
```

These commands organize records only. They do not contact anyone, confirm consent automatically or substitute for legal compliance.

### CSV format

Required columns: `name` and at least one of `email`, `phone`. Phone numbers must include a leading + and country code; spacing, hyphens, parentheses and periods are normalized. Extra columns are ignored. The import returns counts and error row numbers. Duplicate contacts are skipped rather than overwritten; conflicts should be reviewed manually.

## Privacy and security

Your local database contains personal information and is **not encrypted by the app**. Keep it in a secure location, restrict filesystem access, back it up responsibly, and never commit it to GitHub. The `erase` command deletes the database records and associated consent events, but backups and filesystem remnants may remain. The CLI output can contain personal data: avoid sharing it. No third-party network requests are made.

## Tests

```sh
python -m unittest -v
```

Tests cover normalization, duplicate handling, conflicting identifiers, consent and follow-up gates, withdrawal, erasure and summary counts.

## Roadmap

- Accessible local dashboard
- Configurable data retention and encrypted backups
- Import preview and manual conflict resolution

Open an issue with a reproducible example using fictional data. Do not upload customer details.

## License

MIT. See LICENSE.
