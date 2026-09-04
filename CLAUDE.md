# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A deliberately tiny, read-only demo that pulls HubSpot contacts (and the companies
each contact is linked to), prints a summary, and writes both `contacts.csv` and a `contacts.db` SQLite file. It exists
to be a clean, safe starting point for someone who is "vibe coding" — likely a
beginner with little or no Python experience who is changing it with your help.

**The audience shapes every decision here.** Keep that in mind when you edit:

- Keep code beginner-readable. Plain-English comments, descriptive names, top-to-bottom
  flow (read `main()` last — it ties the helpers together). Match the existing comment
  density and tone; don't add jargon.
- It only ever **reads** from HubSpot. Do not add create/update/delete behavior, or new
  scopes beyond reading, unless the user explicitly asks. The "read-only and safe" promise
  is a feature, not an accident.
- Prefer the smallest change that works over a clever or "production-grade" one. No new
  dependencies, frameworks, or abstraction layers unless the user asks for them.

## Common commands

```bash
# One-time setup (creates an isolated venv and installs the two runtime deps)
python3 -m venv venv
source venv/bin/activate          # Windows: venv\Scripts\Activate.ps1
pip install -r requirements.txt

# Run the script (needs a valid token in .env — see README Step 1 & 4)
python pull_contacts.py

# Explore the pulled data (reads contacts.db; run pull_contacts.py first)
python report.py

# Tests (requirements-dev.txt adds pytest on top of requirements.txt)
pip install -r requirements-dev.txt
python -m pytest -v

# Run a single test
python -m pytest test_mapping.py::test_maps_contact_with_two_companies -v
```

There is no build step, linter, or formatter configured. A GitHub Actions workflow
(`.github/workflows/ci.yml`) runs the test suite on every push.

## Architecture (the big picture)

Everything lives in one file, `pull_contacts.py`, organized into labelled sections.
The flow in `main()` is a two-phase pipeline:

1. **`list_contacts`** — pages the `crm/v3/objects/contacts` endpoint until it hits the
   contact cap (`MAX_CONTACTS`, default 100, overridable with `MAX_CONTACTS` in `.env`).
   It asks for `associations=companies`, so every contact arrives with its linked company
   IDs; the pure helper `company_ids_from_contact` pulls them out (deduplicated, because
   HubSpot lists a company once per association label).
2. **`batch_read_companies`** — fetches all referenced companies in one batched call
   (chunks of 100). Returns `{company_id: company_record}`.

Then `map_contact` flattens each contact + its companies into a row, and
`write_csv`, `write_sqlite`, and `print_summary` output the results.

Key things that span multiple functions:

- **`map_contact` is a pure function** (no network calls). That is *why* the tests target
  it. Put any new data-shaping logic here so it stays unit-testable. `main()` attaches the
  company IDs onto each contact dict as `contact["company_ids"]` before mapping — that key
  is the contract between the fetch phase and `map_contact`.
- **`FIELDNAMES` is the single source of truth for CSV columns.** It must stay in lockstep
  with the dict `map_contact` returns. Adding/removing a column means editing both, plus the
  README's column list and the assertions in `test_mapping.py`. It also drives the SQLite
  table schema — the same field names become the column names in `contacts.db`, plus one
  database-only column, `last_pulled_at`, that `write_sqlite` stamps itself (it is *not* in
  `FIELDNAMES` or the CSV; keep it that way).
- **Two outputs, different semantics.** `write_csv` overwrites `contacts.csv` with a
  fresh snapshot of the current pull; `write_sqlite` upserts the same rows into
  `contacts.db` (stdlib `sqlite3`, no dependency), matched on `contact_id`, so the
  database accumulates across runs and is never dropped. Both consume the identical
  rows from `map_contact`. Because the table is created once with
  `CREATE TABLE IF NOT EXISTS`, changing `FIELDNAMES` later does not migrate an
  existing `contacts.db` — delete the file and re-run to rebuild it. The one exception is
  `last_pulled_at`: `_add_column_if_missing` adds it to older databases in place, so
  upgrading never loses rows.
  `write_sqlite` returns the total number of rows now in the table, which `main`
  passes to `print_summary` so the summary distinguishes the accumulating DB
  total from the per-run CSV count. `report.py` uses `last_pulled_at` to count contacts
  missing from the latest pull.
- **`report.py` is a separate, read-only reader.** It opens `contacts.db` and prints
  example aggregate queries (`build_report` returns a dict; `print_report`/`main` display
  it). It deliberately lives outside `pull_contacts.py` to keep the pull script focused.
- **Tests, and the one gap.** `test_mapping.py` (map_contact), `test_csv.py` (write_csv),
  `test_database.py` (write_sqlite + summary), `test_report.py` (report queries),
  `test_config.py` (load_token + load_max_contacts, including bad `MAX_CONTACTS`
  values), and `test_api.py` (the network helpers, with `requests.request` and
  `time.sleep` monkeypatched — no live account needed). The live HubSpot path has
  **not** been exercised end-to-end against a real token yet; treat the API code as
  reference until validated with a real run.
- **All HTTP goes through `_request`.** It centralizes auth headers, the 30s timeout, 429
  retry/back-off, and translation of 401/403/other failures into plain-English
  `HubSpotError` messages. `main()` catches `HubSpotError` and prints it. Reuse `_request`
  for any new endpoint instead of calling `requests` directly, and keep error messages
  human-friendly and actionable (they double as the README troubleshooting table).
- **Deliberate behavior worth not "fixing" by accident:** `primary_company_domain` reports
  only the *first* linked company's domain and does not fall through to others if it's blank.
  A company ID that's missing from `companies_by_id` still counts toward `company_count` but
  contributes no name. Both are documented in code and pinned by tests — change them only on
  purpose.
- **Config:** the token is read from `.env` via `load_token`; an optional `MAX_CONTACTS` override via `load_max_contacts` (rejects non-numeric or non-positive values with a `HubSpotError`). `main()` rejects an empty token
  and the placeholder string `paste-your-private-app-token-here`. `.env`, `*.csv`, and `*.db` are
  gitignored.

## Extending it — ask before you build

The README's "Vibe-coding it further" section invites changes like pulling deals instead of
companies, adding fields (e.g. `lifecyclestage`), or filtering contacts. These requests are
usually underspecified. **Before writing code, ask the user enough to know exactly what they
want** — don't guess and don't silently pick defaults on choices that change the output.
Good things to clarify:

- **Which objects/fields?** Exact HubSpot property names (e.g. `lifecyclestage`,
  `dealstage`) and what the CSV columns should be called.
- **New scopes?** Pulling deals/tickets needs a new read scope on their Private App
  (e.g. `crm.objects.deals.read`). Confirm they can add it, and update README Step 1.
- **Filtering rules:** e.g. "contacts with ≥1 company" — what's the exact condition, and keep
  or drop the rest?
- **Scale:** if they want thousands of records, set `MAX_CONTACTS` in `.env`. The pull is
  already only two API calls per 100 contacts, so large pulls are fine, just slower.

When you do extend: thread new fields through `map_contact`, update `FIELDNAMES`, add/adjust
a test in `test_mapping.py`, and update the README (column list + any new setup step) so the
docs stay true for the next person who picks this up.
