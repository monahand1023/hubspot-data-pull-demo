# SQLite Upsert Export Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Persist each HubSpot pull into a local `contacts.db` (built-in `sqlite3`) alongside the existing CSV, upserting on the HubSpot contact id so re-runs update rather than duplicate or drop.

**Architecture:** All code stays in the single file `pull_contacts.py`, following its existing labelled-section style. `contact_id` is added to `FIELDNAMES` (the single source of truth for columns) and to `map_contact`'s output, so the same mapped rows feed both the CSV and a new `write_sqlite` function. `write_sqlite` creates the table once (`CREATE TABLE IF NOT EXISTS`) and upserts with `ON CONFLICT(contact_id) DO UPDATE`.

**Tech Stack:** Python 3, standard-library `sqlite3` (no new dependency), `pytest` for tests.

---

## File Structure

- **Modify** `pull_contacts.py` — add `import sqlite3`; add `"contact_id"` to `FIELDNAMES`; add `contact_id` to `map_contact`; add a new "Saving to a database" section with `_sqlite_column_type` + `write_sqlite`; call `write_sqlite` in `main`; extend `print_summary`.
- **Modify** `test_mapping.py` — update the full-equality assertion to include `contact_id`.
- **Create** `test_database.py` — tests for `write_sqlite` and `print_summary`.
- **Modify** `.gitignore` — ignore `*.db`.
- **Modify** `README.md` — document the new `contact_id` CSV column and the `contacts.db` output.
- **Modify** `CLAUDE.md` — note the second output, upsert semantics, and schema caveat.

---

### Task 1: Add `contact_id` to the mapped row

**Files:**
- Modify: `pull_contacts.py` (`FIELDNAMES`, `map_contact`)
- Test: `test_mapping.py`

- [ ] **Step 1: Update the failing test**

In `test_mapping.py`, change the expected dict in `test_maps_contact_with_two_companies` to include `contact_id` as the first key (the test contact already has `"id": "1"`):

```python
    assert row == {
        "contact_id": "1",
        "first_name": "Ada",
        "last_name": "Lovelace",
        "email": "ada@example.com",
        "phone": "+1 555 0100",
        "company_count": 2,
        "company_names": "Analytical Engines; Difference Co",
        "primary_company_domain": "analytical.example",
    }
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest test_mapping.py::test_maps_contact_with_two_companies -v`
Expected: FAIL — the actual dict has no `contact_id` key (KeyError/AssertionError on the dict comparison).

- [ ] **Step 3: Add `contact_id` to `FIELDNAMES`**

In `pull_contacts.py`, change `FIELDNAMES` to put `"contact_id"` first:

```python
FIELDNAMES = [
    "contact_id",
    "first_name",
    "last_name",
    "email",
    "phone",
    "company_count",
    "company_names",
    "primary_company_domain",
]
```

- [ ] **Step 4: Add `contact_id` to `map_contact`'s return**

In `pull_contacts.py`, add the `contact_id` entry as the first key of the dict returned by `map_contact`:

```python
    return {
        "contact_id": str(contact.get("id") or ""),
        "first_name": (props.get("firstname") or "").strip(),
        "last_name": (props.get("lastname") or "").strip(),
        "email": (props.get("email") or "").strip(),
        "phone": (props.get("phone") or "").strip(),
        "company_count": len(company_ids),
        "company_names": "; ".join(names),
        "primary_company_domain": primary_company_domain,
    }
```

- [ ] **Step 5: Run the full mapping suite to verify it passes**

Run: `python -m pytest test_mapping.py -v`
Expected: PASS (all 4 tests). The three tests that assert on specific keys are unaffected because their contacts already carry an `id` and they don't assert full-dict equality.

- [ ] **Step 6: Commit**

```bash
git add pull_contacts.py test_mapping.py
git commit -m "feat: include HubSpot contact_id in each mapped row"
```

---

### Task 2: Add `write_sqlite`

**Files:**
- Modify: `pull_contacts.py` (add `import sqlite3`; new "Saving to a database" section)
- Test: `test_database.py` (create)

- [ ] **Step 1: Write the failing tests**

Create `test_database.py`:

```python
import sqlite3

from pull_contacts import FIELDNAMES, write_sqlite


def _row(contact_id, **overrides):
    base = {
        "contact_id": contact_id,
        "first_name": "Ada",
        "last_name": "Lovelace",
        "email": "ada@example.com",
        "phone": "",
        "company_count": 1,
        "company_names": "Analytical Engines",
        "primary_company_domain": "analytical.example",
    }
    base.update(overrides)
    return base


def _read_all(path):
    connection = sqlite3.connect(path)
    try:
        connection.row_factory = sqlite3.Row
        cursor = connection.execute("SELECT * FROM contacts ORDER BY contact_id")
        return [dict(record) for record in cursor.fetchall()]
    finally:
        connection.close()


def test_writes_and_reads_back(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([_row("1")], db)

    rows = _read_all(db)

    assert len(rows) == 1
    assert rows[0]["contact_id"] == "1"
    assert rows[0]["company_count"] == 1  # stored as an integer
    assert set(rows[0].keys()) == set(FIELDNAMES)


def test_upsert_updates_existing_row(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([_row("1", email="old@example.com")], db)
    write_sqlite([_row("1", email="new@example.com")], db)

    rows = _read_all(db)

    assert len(rows) == 1  # same contact_id -> updated, not duplicated
    assert rows[0]["email"] == "new@example.com"


def test_accumulates_new_contacts_across_runs(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([_row("1")], db)
    write_sqlite([_row("2")], db)

    rows = _read_all(db)

    assert [record["contact_id"] for record in rows] == ["1", "2"]  # prior row preserved


def test_empty_pull_still_creates_table(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([], db)

    assert _read_all(db) == []  # table exists, no rows
```

- [ ] **Step 2: Run the tests to verify they fail**

Run: `python -m pytest test_database.py -v`
Expected: FAIL at import — `ImportError: cannot import name 'write_sqlite'`.

- [ ] **Step 3: Add the `sqlite3` import**

In `pull_contacts.py`, add `sqlite3` to the standard-library imports (between `os` and `sys`):

```python
import csv
import os
import sqlite3
import sys
import time
```

- [ ] **Step 4: Implement `write_sqlite`**

In `pull_contacts.py`, add a new section after `write_csv` (and before `print_summary`), in the "Showing and saving the results" area:

```python
# --- Saving to a database ---------------------------------------------------

def _sqlite_column_type(field):
    """The SQLite column declaration for one FIELDNAMES entry."""
    if field == "contact_id":
        return "TEXT PRIMARY KEY"
    if field == "company_count":
        return "INTEGER"
    return "TEXT"


def write_sqlite(rows, path="contacts.db"):
    """Upsert the mapped rows into a local SQLite database.

    Creates contacts.db (and a `contacts` table whose columns come from
    FIELDNAMES) if they don't exist yet, then inserts each row — updating any
    contact we've seen before, matched on contact_id. Nothing is ever dropped,
    so the database accumulates everyone you have ever pulled. Compare this with
    contacts.csv, which is a fresh snapshot of only the latest run.
    """
    columns_sql = ", ".join(
        f"{field} {_sqlite_column_type(field)}" for field in FIELDNAMES
    )
    placeholders = ", ".join("?" for _ in FIELDNAMES)
    updates_sql = ", ".join(
        f"{field}=excluded.{field}" for field in FIELDNAMES if field != "contact_id"
    )
    insert_sql = (
        f"INSERT INTO contacts ({', '.join(FIELDNAMES)}) VALUES ({placeholders}) "
        f"ON CONFLICT(contact_id) DO UPDATE SET {updates_sql}"
    )

    connection = sqlite3.connect(path)
    try:
        connection.execute(f"CREATE TABLE IF NOT EXISTS contacts ({columns_sql})")
        connection.executemany(
            insert_sql, [[row[field] for field in FIELDNAMES] for row in rows]
        )
        connection.commit()
    finally:
        connection.close()
```

- [ ] **Step 5: Run the tests to verify they pass**

Run: `python -m pytest test_database.py -v`
Expected: PASS (all 4 tests).

- [ ] **Step 6: Commit**

```bash
git add pull_contacts.py test_database.py
git commit -m "feat: add write_sqlite to upsert pulled contacts into contacts.db"
```

---

### Task 3: Wire `write_sqlite` into `main` and report both outputs

**Files:**
- Modify: `pull_contacts.py` (`print_summary`, `main`)
- Test: `test_database.py` (add one test)

- [ ] **Step 1: Write the failing test**

Append to `test_database.py`:

```python
def test_print_summary_mentions_both_outputs(capsys):
    from pull_contacts import print_summary

    print_summary([], "contacts.csv", "contacts.db")

    out = capsys.readouterr().out
    assert "contacts.csv" in out
    assert "contacts.db" in out
```

- [ ] **Step 2: Run the test to verify it fails**

Run: `python -m pytest test_database.py::test_print_summary_mentions_both_outputs -v`
Expected: FAIL — `print_summary` currently accepts only `(rows, path=...)`, so passing a third positional argument raises `TypeError`.

- [ ] **Step 3: Extend `print_summary`**

In `pull_contacts.py`, change the `print_summary` signature and its final line:

```python
def print_summary(rows, csv_path="contacts.csv", db_path="contacts.db"):
    """Print a short, readable summary to the screen."""
    print(f"\nPulled {len(rows)} contact(s) from HubSpot:\n")
    for row in rows:
        name = f"{row['first_name']} {row['last_name']}".strip() or "(no name)"
        email = row["email"] or "(no email)"
        companies = row["company_names"] or "(no companies)"
        print(f"  - {name}  |  {email}  |  companies: {companies}")
    print(f"\nSaved {len(rows)} row(s) to {csv_path} and {db_path}\n")
```

- [ ] **Step 4: Call `write_sqlite` in `main`**

In `pull_contacts.py`, in `main`, add the `write_sqlite` call between `write_csv` and `print_summary`:

```python
        rows = [map_contact(contact, companies_by_id) for contact in contacts]
        write_csv(rows)
        write_sqlite(rows)
        print_summary(rows)
```

- [ ] **Step 5: Run the full suite to verify everything passes**

Run: `python -m pytest -v`
Expected: PASS (4 mapping tests + 5 database tests = 9 passing).

- [ ] **Step 6: Commit**

```bash
git add pull_contacts.py test_database.py
git commit -m "feat: write contacts.db each run and report both outputs"
```

---

### Task 4: Documentation and .gitignore

**Files:**
- Modify: `.gitignore`, `README.md`, `CLAUDE.md`

- [ ] **Step 1: Ignore database files**

In `.gitignore`, under the "Pulled data — never commit real records" section, add `*.db` beneath `*.csv`:

```
# Pulled data — never commit real records
*.csv
*.db
```

- [ ] **Step 2: Update the README CSV column description**

In `README.md`, in Step 5, update the sentence listing the CSV columns so it begins with the new id column. Replace:

```
first name, last name, email, phone, number of associated companies, company
name(s), and the primary company's domain.
```

with:

```
the HubSpot contact id, first name, last name, email, phone, number of
associated companies, company name(s), and the primary company's domain.
```

- [ ] **Step 3: Add a README section about the database output**

In `README.md`, immediately after the Step 5 paragraph about the empty-account case (the line that ends "That's normal, not an error."), add:

```markdown
### You also get a database file

Each run writes `contacts.db` next to the CSV — a tiny [SQLite](https://www.sqlite.org/)
database (SQLite is built into Python, so there's nothing extra to install). Unlike
the CSV, which is rewritten as a fresh snapshot every run, the database **accumulates**:
contacts are matched on their HubSpot id, so re-running updates the people it already
knows and adds new ones, without ever dropping data.

Peek at it from the terminal:

\`\`\`bash
sqlite3 contacts.db "SELECT first_name, last_name, email FROM contacts;"
\`\`\`

…or open `contacts.db` in the free [DB Browser for SQLite](https://sqlitebrowser.org/)
app to click around.

> **If you change the CSV columns** (e.g. add a field by editing `FIELDNAMES`):
> the existing `contacts.db` keeps its old shape. Delete `contacts.db` and run the
> script again to rebuild it with the new columns.
```

(When you write this into the file, use real triple-backticks — the `\`\`\`` above are escaped only so this plan renders.)

- [ ] **Step 4: Update CLAUDE.md**

In `CLAUDE.md`, update the architecture notes so the next agent knows about the second output. In the bullet about `FIELDNAMES`, append a sentence noting it now also drives the SQLite schema. Then add a new bullet after the `FIELDNAMES` bullet:

```markdown
- **Two outputs, different semantics.** `write_csv` overwrites `contacts.csv` with a
  fresh snapshot of the current pull; `write_sqlite` upserts the same rows into
  `contacts.db` (stdlib `sqlite3`, no dependency), matched on `contact_id`, so the
  database accumulates across runs and is never dropped. Both consume the identical
  rows from `map_contact`. Because the table is created once with
  `CREATE TABLE IF NOT EXISTS`, changing `FIELDNAMES` later does not migrate an
  existing `contacts.db` — delete the file and re-run to rebuild it.
```

Also update the "What this is" opening line to mention the database, replacing
"prints a summary, and writes `contacts.csv`" with
"prints a summary, and writes both `contacts.csv` and a `contacts.db` SQLite file".

- [ ] **Step 5: Verify the suite still passes and commit**

Run: `python -m pytest -v`
Expected: PASS (9 tests — docs changes don't affect tests, this is a sanity check).

```bash
git add .gitignore README.md CLAUDE.md
git commit -m "docs: document contacts.db output and contact_id column"
```

---

## Self-Review

**1. Spec coverage:**
- SQLite local file, stdlib, no deps → Task 2 (`sqlite3`, `write_sqlite`). ✓
- Flat table from `FIELDNAMES` → Task 2 (`_sqlite_column_type`, `columns_sql`). ✓
- Upsert, never drop, `CREATE TABLE IF NOT EXISTS` + `ON CONFLICT DO UPDATE` → Task 2. ✓
- Key = `contact_id` (HubSpot id), added to `FIELDNAMES` and CSV → Task 1. ✓
- Write both outputs every run → Task 3 (`main`). ✓
- `print_summary` reports the db → Task 3. ✓
- Empty pull still creates the table → Task 2 (`test_empty_pull_still_creates_table`, no early return). ✓
- Tests: write/read-back, upsert-updates-not-duplicates, accumulation → Task 2. ✓
- `test_mapping.py` updated for `contact_id` → Task 1. ✓
- Error handling unwrapped, matches `write_csv` → Task 2 (`try/finally` only closes the connection; no `HubSpotError`). ✓
- Docs: README columns + db note + peek + delete-db tip; `.gitignore` `*.db`; CLAUDE.md → Task 4. ✓

**2. Placeholder scan:** No TBD/TODO; every code step shows complete code. ✓

**3. Type consistency:** `write_sqlite(rows, path)`, `_sqlite_column_type(field)`, `print_summary(rows, csv_path, db_path)`, and `FIELDNAMES` (with `contact_id` first) are used consistently across Tasks 1–4. The `excluded.<field>` upsert references match the inserted columns. ✓
