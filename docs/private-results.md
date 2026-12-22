# Local records and recovery

Use the snapshot shape in `seed_demo.py` for version 1. For genuine records set `source` to `eservices_manual`, use the reported `as_of` date and supply every term with `start` (YYYY-MM), `sgpa` and `modules`. Each module needs `code`, `title`, `credits` and `grade`. GPA values are decimal strings or null. Preserve missing grades as null. Use integers or decimal strings for credits. `records.normalize` defines optional enrolments and outstanding credit checks. Imports preserve history and reject mixed sources. Never put raw portal exports in the project.

Use a private local SQLite backup via the SQLite backup API before imports or upgrades. Test restoration in a separate directory. Do not copy an active database file without its transaction state. Do not share the backup or CLI output.

## Optional fee integration

Place receipt PDFs directly in the dedicated `acadnode-inbox` under the school root, or set `ACADNODE_INBOX`. Install Poppler and set `ACADNODE_PDFTOTEXT` to its executable if not on PATH. Set `ACADNODE_HEALTH` to a trusted local Bash script that checks the privacy service, exits zero and reports `healthy` only on success. Missing checks block sync. Never substitute a success stub. Run `python3 acadnode_cli.py sync-fees` only after reviewing the folder. Check review counts before relying on totals.

In private JSON, `application_fee` and `sfc_topup` optionally match `YYYY-MM-DD:integer_cents` on a paid receipt or its credit respectively. Leave them empty unless the match is unique and verified. A refund requires an existing `confirmed_ns_refund` link. A new database has no assumed subsidy. `recognised_cu` is optional verified free credit without a module code; leave blank unless the official difference is confirmed. These settings do not import records.
