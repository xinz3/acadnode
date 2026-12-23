# AcadNode

Self-hosted student dashboard for deadlines, grades, fees, and course files.

![Python](https://img.shields.io/badge/Python-3.9%2B-3776AB?style=for-the-badge&labelColor=3B3F45&logo=python&logoColor=white)
&nbsp;
![SQLite](https://img.shields.io/badge/SQLite-local-003B57?style=for-the-badge&labelColor=3B3F45&logo=sqlite&logoColor=white)
&nbsp;
![macOS](https://img.shields.io/badge/macOS-supported-555555?style=for-the-badge&labelColor=3B3F45&logo=apple&logoColor=white)
&nbsp;
![Linux](https://img.shields.io/badge/Linux-supported-FCC624?style=for-the-badge&labelColor=3B3F45&logo=linux&logoColor=white)

![Self-Hosted](https://img.shields.io/badge/Self--Hosted-0F766E?style=for-the-badge&labelColor=3B3F45)
&nbsp;
![Tailscale private HTTPS](https://img.shields.io/badge/Tailscale-HTTPS-242424?style=for-the-badge&labelColor=3B3F45&logo=tailscale&logoColor=white)
&nbsp;
![License](https://img.shields.io/badge/License-MIT-green.svg?style=for-the-badge&labelColor=3B3F45)
&nbsp;
[![Hermes Agent](https://img.shields.io/badge/Hermes-Agent-7C3AED?style=for-the-badge&labelColor=3B3F45)](https://github.com/NousResearch/hermes-agent)
&nbsp;
[![Discord](https://img.shields.io/badge/Discord-5865F2?style=for-the-badge&labelColor=3B3F45&logo=discord&logoColor=white)](https://discord.com)

## 📚 Table of contents

- [✨ Features](#-features)
- [📸 Screenshots](#-screenshots)
- [🚀 Quick Start](#-quick-start)
- [⚙ Configuration](#-configuration)
- [🔒 Private Records and Recovery](#-private-records-and-recovery)
- [📝 Notes](#-notes)
- [🧪 Testing](#-testing)
- [🗃 Project Structure](#-project-structure)
- [🤖 AI Agent Setup](#-ai-agent-setup)
- [⚖ License](#-license)

## ✨ Features

- Plan assignments, quizzes and Zoom or campus classes in Singapore time. Deadlines within 72 hours stand out in amber.
- View official GPA by semester and track earned, in-progress and remaining credit units.
- Sync receipts from a local folder and track invoices, PSEA and SkillsFuture Credit.
- Preview PDFs, download course files and upload new files without overwriting existing ones.
- Log updates from Discord through Hermes Agent or another local AI agent using `acadnode_cli.py`.

[↑ Back to top](#-table-of-contents)

## 📸 Screenshots

The previews use the [SUSS Bachelor of Accountancy](https://suss.edu.sg) curriculum (170 CU) as an example. All screenshot records are fictional demo data. If you study at another university or in another programme, give [AGENTS.md](AGENTS.md) and your programme handbook to your AI coding agent so it can adapt the grading scale, modules and degree audit.

### Desktop Previews

| Desktop · Home Planner |
| --- |
| ![Home Planner](assets/screenshots/01-home.png) |

| Desktop · Results & GPA |
| --- |
| ![Results & GPA](assets/screenshots/02-gpa-results.png) |

| Desktop · Graduation Audit (170 CU) |
| --- |
| ![Graduation Audit (170 CU)](assets/screenshots/03-degree-audit.png) |

| Desktop · Fees & Credits |
| --- |
| ![Fees & Credits](assets/screenshots/04-fees.png) |

| Desktop · Course Files |
| --- |
| ![Course Files](assets/screenshots/05-files.png) |

### Mobile Previews

| Mobile · Home | Mobile · Results & GPA | Mobile · Graduation Audit |
| --- | --- | --- |
| ![Home](assets/screenshots/06-mobile-home.png) | ![Results & GPA](assets/screenshots/07-mobile-gpa.png) | ![Graduation Audit](assets/screenshots/08-mobile-audit.png) |

| Mobile · Fees & Credits | Mobile · Course Files |
| --- | --- |
| ![Fees & Credits](assets/screenshots/09-mobile-fees.png) | ![Course Files](assets/screenshots/10-mobile-files.png) |

[↑ Back to top](#-table-of-contents)

## 🚀 Quick Start

From the project folder on macOS or Linux with Python 3.9+ and time zone data:

```sh
python3 seed_demo.py --serve
```

The fictional demo listens on `0.0.0.0:8765` without authentication. Use only on a trusted network. Open http://127.0.0.1:8765/ locally or `http://<host-LAN-IPv4>:8765/` from another device. For local access only, run `python3 seed_demo.py --serve --host 127.0.0.1 --port 8765`. Press Ctrl+C to discard the temporary database.

For a private install, configure your paths below, create the database parent and school folders, then import your records using the [private records and recovery guide](#-private-records-and-recovery). Use a new database, not the demo.

[↑ Back to top](#-table-of-contents)

## ⚙ Configuration

Copy [config.example.json](config.example.json) outside the repo. Set `db` and `school` to absolute paths. Export `ACADNODE_CONFIG` with the path to your copy. Variables in [.env.example](.env.example) override JSON when exported. AcadNode does not load `.env` automatically.

For a local preview on a trusted single-user host, set `ACADNODE_DB` to your database path and run:

```sh
export PYTHONPATH="$PWD/backend"
python3 -m acadnode.private_web --db "$ACADNODE_DB" --port 8765
```

For remote access, stop the preview first. Configure authenticated LAN TLS with a private LAN address, matching certificate and key, and a private password file (at least 8 ASCII letters or digits; use a unique, randomly generated password). Set `TAILNET_HOST` to the full MagicDNS hostname and `OWNER_FILE` to a file containing your Tailscale login.

```sh
python3 -m acadnode.private_web --db "$ACADNODE_DB" --port 8443 \
  --bind "$LAN_IP" --cert "$TLS_CERT" --key "$TLS_KEY" \
  --password-file "$PASSWORD_FILE" --tailnet-host "$TAILNET_HOST" \
  --tailnet-owner-file "$OWNER_FILE"
```

In another terminal, check that the Serve route is free before adding it:

```sh
tailscale serve status
tailscale serve --bg --https=8443 http://127.0.0.1:8443
```

[↑ Back to top](#-table-of-contents)

## 🔒 Private Records and Recovery

Use the snapshot shape in `seed_demo.py` for version 1. For genuine records, set `source` to `eservices_manual`, use the reported `as_of` date, and supply every term with `start` (`YYYY-MM`), `sgpa` and `modules`. Each module needs `code`, `title`, `credits` and `grade`. GPA values are decimal strings or null. Preserve missing grades as null. Use integers or decimal strings for credits. `records.normalize` defines optional enrolments and outstanding credit checks. Imports preserve history and reject mixed sources. Never put raw portal exports in the project.

Before imports or upgrades, make a private local SQLite backup using the SQLite backup API. Test restoration in a separate directory. Do not copy an active database file without its transaction state. Do not share the backup or CLI output.

For optional fee integration, place receipt PDFs directly in the dedicated `acadnode-inbox` under the school root, or set `ACADNODE_INBOX`. Install Poppler and set `ACADNODE_PDFTOTEXT` to its executable if it is not on PATH. Set `ACADNODE_HEALTH` to a trusted local Bash script that checks the privacy service, exits zero and reports `healthy` only on success. Missing checks block sync. Never substitute a success stub. Run `python3 acadnode_cli.py sync-fees` only after reviewing the folder, then check review counts before relying on totals.

In private JSON, `application_fee` and `sfc_topup` optionally match `YYYY-MM-DD:integer_cents` on a paid receipt or its credit. Leave them empty unless the match is unique and verified. A refund requires an existing `confirmed_ns_refund` link. A new database has no assumed subsidy. `recognised_cu` is optional verified free credit without a module code; leave it blank unless the official difference is confirmed. These settings do not import records.

[↑ Back to top](#-table-of-contents)

## 📝 Notes

- A Mac mini, Raspberry Pi or NAS can keep the dashboard and Discord agent online. Both stop when their host sleeps.
- Install Tailscale on the host and your phone or PC. Enable MagicDNS and HTTPS, restrict access to your account and use Serve, not Funnel. No public port forwarding or purchased domain is needed.
- Keep SQLite on local storage. Only the course files need to live on a network share.
- The demo and default audit use the [SUSS Part-Time Bachelor of Accountancy](https://suss.edu.sg) (Direct Honours) as an example: 170 CU, split into 30 CU SUSS Core, 110 CU Major Compulsory and 30 CU Free Electives or Minor. Verify the course list for your intake. For other programmes, see [AI Agent Setup](#-ai-agent-setup).
- Demo receipts already reflect S$500.00 Age 25 SkillsFuture Credit. Subtracting the S$3,000.00 NS PSEA refund once leaves S$2,908.35 paid.

[↑ Back to top](#-table-of-contents)

## 🧪 Testing

```sh
PYTHONPATH=backend python3 -m unittest discover -s tests -q
```

[↑ Back to top](#-table-of-contents)

## 🗃 Project Structure

> ```text
> acadnode/
> ├── assets/screenshots/   # Demo previews
> ├── backend/acadnode/     # Dashboard, records and local server
> ├── tests/                # Synthetic fixtures and tests
> ├── acadnode_cli.py       # Local agent bridge
> ├── seed_demo.py          # Disposable preview
> ├── config.example.json   # JSON settings
> ├── .env.example          # Optional environment overrides
> ├── AGENTS.md             # Coding agent guide
> ├── SKILL.md              # Discord agent template
> └── LICENSE
> ```

[↑ Back to top](#-table-of-contents)

## 🤖 AI Agent Setup

The demo uses the [SUSS Bachelor of Accountancy](https://suss.edu.sg) curriculum (170 CU) as an example. For another university or programme, give your coding agent [AGENTS.md](AGENTS.md) and your public programme handbook so it can adapt the grading scale, modules and degree audit.

For changes that span curriculum rules and UI layouts, use a coding model. As of 23 Dec 2026, options include [Claude Opus 5.6](https://www.anthropic.com/claude/opus), [GPT-6.3 Astra](https://developers.openai.com/api/docs/models/gpt-6.3-astra), and [Gemini 4 Neon](https://blog.google/innovation-and-ai/models-and-research/gemini-models/introducing-gemini-4-neon/). Ask it to update the rules, layouts, and tests together. Check the result against your handbook before using real records.

Use [SKILL.md](SKILL.md) to connect an existing Discord agent in a private channel.

> Adapt the grading scale and degree audit to my cohort. Ask about missing rules, test with fictional records and show me the diff before deployment.

[↑ Back to top](#-table-of-contents)

## ⚖ License

MIT. See [LICENSE](LICENSE).

[↑ Back to top](#-table-of-contents)
