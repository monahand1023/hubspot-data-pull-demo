# Design: Persist each pull to SQLite via upsert

**Date:** 2026-06-05
**Status:** Approved (pending spec review)

## Goal

Add the ability to save the pulled HubSpot data into a database, in addition to
the existing `contacts.csv` output. The data must land in a real, queryable
datastore without breaking this repo's "clone and run" promise for a beginner /
"vibe coding" audience.

## Decisions (settled during brainstorming)

| Decision | Choice | Why |
|---|---|---|
| Database | **SQLite** (local `contacts.db` file) | Built into Python (`sqlite3`) — no new dependency, no server, no credentials. Mirrors how the script already writes a local file. |
| Schema shape | **One flat `contacts` table** mirroring the CSV | Matches what the script already produces; dead simple to understand. |
| Re-run behavior | **Upsert** (never drop) | User wants non-destructive writes. Existing contacts get updated, new ones inserted, prior-run contacts remain. |
| Upsert key | **HubSpot contact ID** (`contact_id`) | Always present and unique — the most reliable key. Avoids the blank-email problem. |
| Outputs | **Write both CSV and DB every run** | No new command-line flags to explain to a beginner. |

## Non-goals

- No create/update/delete against HubSpot. This stays **read-only** against the API.
- No support for server databases (Postgres/MySQL), connection strings, or
  configurable backends. SQLite only.
- No schema auto-migration / `ALTER TABLE` logic (see caveat below).
- No new runtime dependencies.

## Architecture

All work stays in the single file `pull_contacts.py`, following its existing
labelled-section style. One new output function is added, mirroring `write_csv`.

### Schema

A single table, built from `FIELDNAMES` (which remains the single source of truth
for columns), created once and never dropped:

```
TABLE contacts
  contact_id              TEXT PRIMARY KEY   -- HubSpot's stable internal id
  first_name              TEXT
  last_name               TEXT
  email                   TEXT
  phone                   TEXT
  company_count           INTEGER
  company_names           TEXT               -- "Acme; Globex"
  primary_company_domain  TEXT
```

Column type rule when generating the `CREATE TABLE` from `FIELDNAMES`:
`contact_id` → `TEXT PRIMARY KEY`, `company_count` → `INTEGER`, everything
else → `TEXT`.

### Code changes (in `pull_contacts.py`)

1. **`FIELDNAMES`** — add `"contact_id"` as the **first** entry. Because the same
   mapped rows feed both the CSV and the DB, `contact_id` will also appear as the
   first column of `contacts.csv`. This is intentional and useful (a stable handle
   back to HubSpot).

2. **`map_contact`** — add one field to the returned dict:
   `"contact_id": str(contact.get("id") or "")`. The function stays pure (no
   network), so it remains easy to unit-test.

3. **`write_sqlite(rows, path="contacts.db")`** — new function in a new
   "Saving to a database" section:
   - Open `sqlite3.connect(path)`, and guarantee the connection is closed with a
     `try/finally` (note: `with sqlite3.connect()` commits but does **not** close
     the connection, so we close it explicitly).
   - `CREATE TABLE IF NOT EXISTS contacts (...)` derived from `FIELDNAMES` per the
     type rule above.
   - Upsert all rows with a single parameterized `executemany`:
     `INSERT INTO contacts (<cols>) VALUES (<?...>) ON CONFLICT(contact_id) DO UPDATE SET <col>=excluded.<col>`
     for every non-key column.
   - `conn.commit()` before closing.
   - Early-return without touching the file if `rows` is empty? No — still create
     the table so the `.db` exists with the right schema (mirrors how `write_csv`
     writes a header-only file for an empty pull). `executemany` over an empty list
     is a safe no-op.

4. **`main()`** — after `write_csv(rows)`, also call `write_sqlite(rows)`.

5. **`print_summary`** — add a line reporting the database output, e.g.
   `Saved N row(s) to contacts.db`.

### Data flow

`list_contacts` → `get_company_ids_for_contact` (per contact) →
`batch_read_companies` → `map_contact` (now includes `contact_id`) → rows →
`write_csv(rows)` **and** `write_sqlite(rows)` → `print_summary`.

## Behaviors made explicit

1. **CSV and DB diverge over time, by design.** `contacts.csv` is overwritten each
   run (a snapshot of the current pull). `contacts.db` accumulates via upsert
   (everyone ever pulled, with the freshest data per `contact_id`).

2. **Schema-change caveat.** Because the table is created once with
   `CREATE TABLE IF NOT EXISTS` and never dropped, adding or renaming a column in
   `FIELDNAMES` later will **not** alter an existing `contacts.db`. The documented
   fix: delete `contacts.db` and re-run to rebuild it. (No auto-migration — out of
   scope for a demo.)

## Error handling

`write_sqlite` is left unwrapped, matching `write_csv` today. Both are local file
writes; a disk/permissions/locked-file failure surfaces as a normal Python
exception. `HubSpotError` stays reserved for HubSpot API problems and is unchanged.

## Testing

New `test_database.py` (pure stdlib + pytest `tmp_path`, no new test deps):

1. **Write-and-read-back:** call `write_sqlite(rows, tmp_path/"t.db")`, reconnect,
   `SELECT *`, assert the stored rows match the input (including `company_count`
   stored as an integer).
2. **Upsert updates, does not duplicate:** write a contact, then write the **same**
   `contact_id` again with a changed field; assert the table still has one row for
   that id and the field reflects the new value.
3. **Accumulation:** writing a *different* `contact_id` in a later call adds a
   second row (prior row preserved) — proves non-destructive behavior.

Existing `test_mapping.py` is updated: the full-equality assertion in
`test_maps_contact_with_two_companies` must include `"contact_id": "1"`. The other
mapping tests assert on specific keys and are unaffected (their contacts already
carry an `id`).

## Documentation updates

- **README.md:**
  - Update the CSV column list to mention the new leading `contact_id` column.
  - Add a short note that each run also writes `contacts.db`, what it contains,
    and that it accumulates across runs.
  - Show how to peek: `sqlite3 contacts.db "SELECT * FROM contacts;"` or the free
    DB Browser for SQLite app.
  - Add the "delete `contacts.db` and re-run if you change columns" tip.
- **.gitignore:** add `*.db` (real records should not be committed, same as `*.csv`).
- **CLAUDE.md:** note the second output, the upsert semantics, that `FIELDNAMES`
  now also drives the DB schema, and the schema-change caveat.

## Out-of-scope follow-ups (not now)

- Server databases / configurable backend via connection string.
- Schema auto-migration.
- Choosing outputs via command-line flags.
