# Demo Polish Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** Round out the HubSpot demo/POC: clearer DB-total summary wording, automated tests for the network code (without a live account), a small `report.py` that queries the accumulated database, and honest docs about what is and isn't verified end-to-end.

**Architecture:** `pull_contacts.py` stays the single pull script. `write_sqlite` returns the table's total row count so `print_summary` can distinguish the accumulating DB from the per-run CSV. The HTTP boundary (`requests.request`) and `time.sleep` are faked in tests so the real `_request`/`list_contacts`/`get_company_ids_for_contact`/`batch_read_companies` code runs. A new standalone `report.py` reads `contacts.db` and prints example insights.

**Tech Stack:** Python 3, stdlib `sqlite3`, `pytest` + `monkeypatch` (no new runtime or test dependencies).

---

## File Structure

- **Modify** `pull_contacts.py` — `write_sqlite` returns total count; `print_summary` gains `db_total`; `main` threads it through.
- **Modify** `test_database.py` — tests for the returned count and the new summary wording.
- **Create** `test_api.py` — faked-HTTP tests for the network functions.
- **Create** `report.py` — standalone reader that prints insights from `contacts.db`.
- **Create** `test_report.py` — tests for `report.build_report`.
- **Modify** `README.md` — `report.py` usage, updated sample output, "what's tested / not yet end-to-end" section.
- **Modify** `CLAUDE.md` — note the new files, the count return, and the end-to-end caveat.

---

### Task A: DB-total summary wording

**Files:**
- Modify: `pull_contacts.py` (`write_sqlite`, `print_summary`, `main`)
- Test: `test_database.py`

- [ ] **Step 1: Write the failing tests.** Append to `test_database.py`:

```python
def test_write_sqlite_returns_total_row_count(tmp_path):
    db = tmp_path / "t.db"
    assert write_sqlite([_row("1"), _row("2")], db) == 2          # two new rows
    assert write_sqlite([_row("1", email="changed@example.com")], db) == 2  # upsert, no growth
    assert write_sqlite([_row("3")], db) == 3                     # one more added


def test_print_summary_reports_db_total(capsys):
    from pull_contacts import print_summary

    print_summary([_row("1"), _row("2")], "contacts.csv", "contacts.db", db_total=57)

    out = capsys.readouterr().out
    assert "57" in out               # DB total shown
    assert "2 from this run" in out  # current pull count shown
```

- [ ] **Step 2: Run to verify they fail.**
Run: `python -m pytest test_database.py -k "total or db_total" -v`
Expected: FAIL — `write_sqlite` returns `None` (so `== 2` fails) and `print_summary` has no `db_total` parameter (TypeError).

- [ ] **Step 3: Make `write_sqlite` return the total count.** In `pull_contacts.py`, update the docstring's first lines and the `try` block / return. Replace the existing body's tail (the `connection = sqlite3.connect(path)` block) with:

```python
    connection = sqlite3.connect(path)
    try:
        connection.execute(f"CREATE TABLE IF NOT EXISTS contacts ({columns_sql})")
        connection.executemany(
            insert_sql, [[row[field] for field in FIELDNAMES] for row in rows]
        )
        connection.commit()
        total = connection.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
    finally:
        connection.close()
    return total
```

Also append one sentence to the `write_sqlite` docstring: `Returns the total number of contacts now stored in the database.`

- [ ] **Step 4: Extend `print_summary`.** In `pull_contacts.py`, replace the whole `print_summary` function with:

```python
def print_summary(rows, csv_path="contacts.csv", db_path="contacts.db", db_total=None):
    """Print a short, readable summary to the screen."""
    print(f"\nPulled {len(rows)} contact(s) from HubSpot:\n")
    for row in rows:
        name = f"{row['first_name']} {row['last_name']}".strip() or "(no name)"
        email = row["email"] or "(no email)"
        companies = row["company_names"] or "(no companies)"
        print(f"  - {name}  |  {email}  |  companies: {companies}")
    print(f"\nSaved {len(rows)} row(s) to {csv_path}.")
    if db_total is None:
        print(f"Upserted {len(rows)} row(s) into {db_path}.\n")
    else:
        print(
            f"{db_path} now holds {db_total} contact(s) total "
            f"({len(rows)} from this run).\n"
        )
```

- [ ] **Step 5: Thread the count through `main`.** In `pull_contacts.py`, in `main`, replace these three lines:

```python
        write_csv(rows)
        write_sqlite(rows)
        print_summary(rows)
```

with:

```python
        write_csv(rows)
        db_total = write_sqlite(rows)
        print_summary(rows, db_total=db_total)
```

- [ ] **Step 6: Run the full suite.**
Run: `python -m pytest -v`
Expected: PASS. The pre-existing `test_print_summary_mentions_both_outputs` still passes because both `contacts.csv` and `contacts.db` still appear in the output.

- [ ] **Step 7: Commit.**
```bash
git add pull_contacts.py test_database.py
git commit -m "feat: summary reports total contacts in the database"
```

---

### Task B: Tests for the network functions (faked HTTP)

**Files:**
- Test: `test_api.py` (create)

These are characterization tests for existing code. They should PASS against the current implementation; if any fails, that's a real bug to report (do not "fix" the test to hide it — report it as DONE_WITH_CONCERNS).

- [ ] **Step 1: Create `test_api.py`** with this exact content:

```python
"""Tests for the HubSpot API helpers, with the HTTP layer faked.

No real HubSpot account or token is needed: we monkeypatch
`requests.request` (and `time.sleep`) so the real _request / list_contacts /
get_company_ids_for_contact / batch_read_companies code runs against canned
responses. This covers everything except an actual live call.
"""

import pytest
import requests

import pull_contacts
from pull_contacts import (
    HubSpotError,
    _request,
    batch_read_companies,
    get_company_ids_for_contact,
    list_contacts,
)


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, headers=None, text=""):
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}
        self.headers = headers or {}
        self.text = text

    @property
    def ok(self):
        return 200 <= self.status_code < 300

    def json(self):
        return self._json


@pytest.fixture(autouse=True)
def no_sleep(monkeypatch):
    """Never actually sleep during 429 retry tests."""
    monkeypatch.setattr(pull_contacts.time, "sleep", lambda *args, **kwargs: None)


def _patch_requests(monkeypatch, responses):
    """Patch requests.request. `responses` is either a list (returned in order)
    or a callable(method, url, **kwargs) -> FakeResponse. Returns a `calls` list
    that records each invocation as (method, url, kwargs)."""
    if callable(responses):
        handler = responses
    else:
        queue = list(responses)

        def handler(method, url, **kwargs):
            return queue.pop(0)

    calls = []

    def fake(method, url, **kwargs):
        calls.append((method, url, kwargs))
        return handler(method, url, **kwargs)

    monkeypatch.setattr(pull_contacts.requests, "request", fake)
    return calls


def test_request_raises_on_401(monkeypatch):
    _patch_requests(monkeypatch, [FakeResponse(status_code=401)])
    with pytest.raises(HubSpotError) as exc:
        _request("GET", "http://x", "token")
    assert "401" in str(exc.value)


def test_request_raises_on_403(monkeypatch):
    _patch_requests(monkeypatch, [FakeResponse(status_code=403)])
    with pytest.raises(HubSpotError) as exc:
        _request("GET", "http://x", "token")
    assert "403" in str(exc.value)


def test_request_retries_on_429_then_succeeds(monkeypatch):
    calls = _patch_requests(monkeypatch, [
        FakeResponse(status_code=429, headers={"Retry-After": "0"}),
        FakeResponse(status_code=200, json_data={"ok": True}),
    ])
    assert _request("GET", "http://x", "token") == {"ok": True}
    assert len(calls) == 2  # retried once after the 429


def test_request_gives_up_after_repeated_429(monkeypatch):
    _patch_requests(monkeypatch, lambda *a, **k: FakeResponse(status_code=429))
    with pytest.raises(HubSpotError) as exc:
        _request("GET", "http://x", "token", max_retries=3)
    assert "rate-limiting" in str(exc.value).lower()


def test_request_raises_on_other_error(monkeypatch):
    _patch_requests(monkeypatch, [FakeResponse(status_code=500, text="boom")])
    with pytest.raises(HubSpotError) as exc:
        _request("GET", "http://x", "token")
    assert "500" in str(exc.value)


def test_request_raises_on_network_failure(monkeypatch):
    def boom(method, url, **kwargs):
        raise requests.RequestException("no network")

    monkeypatch.setattr(pull_contacts.requests, "request", boom)
    with pytest.raises(HubSpotError) as exc:
        _request("GET", "http://x", "token")
    assert "Could not reach HubSpot" in str(exc.value)


def test_list_contacts_pages_until_no_more(monkeypatch):
    page1 = FakeResponse(json_data={
        "results": [{"id": str(i)} for i in range(100)],
        "paging": {"next": {"after": "100"}},
    })
    page2 = FakeResponse(json_data={
        "results": [{"id": str(i)} for i in range(100, 150)],
    })  # no paging -> stop
    _patch_requests(monkeypatch, [page1, page2])

    contacts = list_contacts("token", max_contacts=1000)

    assert len(contacts) == 150
    assert contacts[0]["id"] == "0"
    assert contacts[-1]["id"] == "149"


def test_list_contacts_respects_max_contacts(monkeypatch):
    page1 = FakeResponse(json_data={
        "results": [{"id": str(i)} for i in range(100)],
        "paging": {"next": {"after": "100"}},
    })
    calls = _patch_requests(monkeypatch, [page1])

    contacts = list_contacts("token", max_contacts=10)

    assert len(contacts) == 10
    assert len(calls) == 1  # stopped after the first page


def test_get_company_ids_parses_and_filters(monkeypatch):
    resp = FakeResponse(json_data={"results": [
        {"toObjectId": 101},
        {"toObjectId": 102},
        {"toObjectId": None},  # filtered out
        {"foo": "bar"},        # no toObjectId -> filtered out
    ]})
    _patch_requests(monkeypatch, [resp])

    assert get_company_ids_for_contact("token", "1") == ["101", "102"]


def test_batch_read_companies_returns_map(monkeypatch):
    resp = FakeResponse(json_data={"results": [
        {"id": "101", "properties": {"name": "Acme", "domain": "acme.example"}},
        {"id": "102", "properties": {"name": "Globex", "domain": "globex.example"}},
    ]})
    _patch_requests(monkeypatch, [resp])

    result = batch_read_companies("token", ["101", "102", "101"])  # duplicate collapses

    assert set(result.keys()) == {"101", "102"}
    assert result["101"]["properties"]["name"] == "Acme"


def test_batch_read_companies_chunks_over_100(monkeypatch):
    ids = [str(i) for i in range(250)]  # -> 3 chunks: 100, 100, 50

    def handler(method, url, **kwargs):
        inputs = kwargs["json"]["inputs"]
        return FakeResponse(json_data={"results": [
            {"id": item["id"], "properties": {"name": f"C{item['id']}", "domain": ""}}
            for item in inputs
        ]})

    calls = _patch_requests(monkeypatch, handler)

    result = batch_read_companies("token", ids)

    assert len(result) == 250
    assert len(calls) == 3  # chunked into three POSTs
```

- [ ] **Step 2: Run the new tests.**
Run: `python -m pytest test_api.py -v`
Expected: PASS (12 tests). If any fail, it indicates a real bug in `pull_contacts.py` — STOP and report it (DONE_WITH_CONCERNS) rather than altering the assertion.

- [ ] **Step 3: Run the full suite.**
Run: `python -m pytest -v`
Expected: all pass.

- [ ] **Step 4: Commit.**
```bash
git add test_api.py
git commit -m "test: cover HubSpot API helpers with faked HTTP responses"
```

---

### Task C: `report.py` — query the accumulated database

**Files:**
- Create: `report.py`
- Test: `test_report.py` (create)

- [ ] **Step 1: Write the failing tests.** Create `test_report.py`:

```python
from pull_contacts import write_sqlite
from report import build_report


def _row(contact_id, **overrides):
    base = {
        "contact_id": contact_id,
        "first_name": "Ada",
        "last_name": "Lovelace",
        "email": "ada@example.com",
        "phone": "",
        "company_count": 1,
        "company_names": "Acme",
        "primary_company_domain": "acme.example",
    }
    base.update(overrides)
    return base


def test_build_report_counts(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([
        _row("1", company_count=2, primary_company_domain="acme.example"),
        _row("2", company_count=0, primary_company_domain="", company_names=""),
        _row("3", company_count=1, primary_company_domain="acme.example"),
    ], db)

    report = build_report(db)

    assert report["total_contacts"] == 3
    assert report["contacts_with_a_company"] == 2
    # acme.example appears for ids 1 and 3; id 2's blank domain is excluded
    assert report["top_company_domains"][0] == ("acme.example", 2)


def test_build_report_most_connected_orders_by_company_count(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([
        _row("1", first_name="Low", company_count=1),
        _row("2", first_name="High", company_count=9),
    ], db)

    report = build_report(db)

    names = [name for name, _ in report["most_connected_contacts"]]
    assert names[0].startswith("High")  # highest company_count first
```

- [ ] **Step 2: Run to verify it fails.**
Run: `python -m pytest test_report.py -v`
Expected: FAIL at import — `ModuleNotFoundError: No module named 'report'`.

- [ ] **Step 3: Create `report.py`** with this exact content:

```python
"""Show a few example insights from the contacts.db that pull_contacts.py builds.

Run `python pull_contacts.py` first to create and fill contacts.db, then run
`python report.py` to see simple summaries. This is a starting point — edit the
queries in build_report() or ask your AI assistant to add your own.

It only reads the local database. It makes no network calls and changes nothing.
"""

import os
import sqlite3
import sys


def build_report(path="contacts.db"):
    """Return a few summary numbers computed from contacts.db.

    Returns a plain dict so it's easy to test and easy to print.
    """
    connection = sqlite3.connect(path)
    try:
        connection.row_factory = sqlite3.Row
        total = connection.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
        with_company = connection.execute(
            "SELECT COUNT(*) FROM contacts WHERE company_count > 0"
        ).fetchone()[0]
        top_domains = [
            (row["primary_company_domain"], row["n"])
            for row in connection.execute(
                "SELECT primary_company_domain, COUNT(*) AS n FROM contacts "
                "WHERE primary_company_domain != '' "
                "GROUP BY primary_company_domain "
                "ORDER BY n DESC, primary_company_domain LIMIT 5"
            ).fetchall()
        ]
        most_connected = [
            (
                f"{row['first_name']} {row['last_name']}".strip() or "(no name)",
                row["company_count"],
            )
            for row in connection.execute(
                "SELECT first_name, last_name, company_count FROM contacts "
                "ORDER BY company_count DESC, contact_id LIMIT 5"
            ).fetchall()
        ]
    finally:
        connection.close()

    return {
        "total_contacts": total,
        "contacts_with_a_company": with_company,
        "top_company_domains": top_domains,
        "most_connected_contacts": most_connected,
    }


def print_report(report):
    """Print a report dict (from build_report) in a friendly way."""
    print(f"\nContacts in the database: {report['total_contacts']}")
    print(f"  ...with at least one company: {report['contacts_with_a_company']}")

    print("\nTop company domains:")
    if report["top_company_domains"]:
        for domain, count in report["top_company_domains"]:
            print(f"  - {domain}  ({count})")
    else:
        print("  (none yet)")

    print("\nMost-connected contacts:")
    if report["most_connected_contacts"]:
        for name, count in report["most_connected_contacts"]:
            label = "company" if count == 1 else "companies"
            print(f"  - {name}  ({count} {label})")
    else:
        print("  (none yet)")
    print()


def main(path="contacts.db"):
    if not os.path.exists(path):
        print(f"No {path} found. Run 'python pull_contacts.py' first to create it.")
        sys.exit(1)
    print_report(build_report(path))


if __name__ == "__main__":
    main()
```

- [ ] **Step 4: Run the tests to verify they pass.**
Run: `python -m pytest test_report.py -v`
Expected: PASS (2 tests).

- [ ] **Step 5: Run the full suite.**
Run: `python -m pytest -v`
Expected: all pass.

- [ ] **Step 6: Commit.**
```bash
git add report.py test_report.py
git commit -m "feat: add report.py to query insights from contacts.db"
```

---

### Task D: Documentation — report.py, updated sample output, and the end-to-end caveat

**Files:**
- Modify: `README.md`, `CLAUDE.md`

- [ ] **Step 1: Update the README sample output** to match the new summary wording. In `README.md`, find the example output block and replace the line:

```
Saved 2 row(s) to contacts.csv and contacts.db
```

with these two lines:

```
Saved 2 row(s) to contacts.csv.
contacts.db now holds 2 contact(s) total (2 from this run).
```

- [ ] **Step 2: Document `report.py`.** In `README.md`, inside the "### You also get a database file" section, immediately AFTER the blockquote tip that begins "**If you change the CSV columns**", add:

~~~
**See insights from the data:** once you've run the pull at least once, run

```bash
python report.py
```

to print a few example summaries (how many contacts, top company domains, the
most-connected people). Open `report.py` and edit the queries — or ask your AI
assistant to add your own.
~~~

(Write REAL triple-backtick fences, not the `~~~` shown here.)

- [ ] **Step 3: Add a "What's tested" section.** In `README.md`, immediately BEFORE the "## Running the tests (optional)" heading, add this new section:

```markdown
## What's tested (and what isn't yet)

This is a proof-of-concept. The automated tests (`python -m pytest`) cover:

- **`map_contact`** — turning raw HubSpot data into clean rows.
- **`write_sqlite`** — creating the table and upserting/accumulating rows.
- **The HubSpot API helpers** — paging, associations, batch reads, and the
  401 / 403 / 429 error handling — using *faked* HTTP responses, so no account
  is needed.
- **`report.py`** — the summary queries.

What has **not** been run yet is the whole thing against a real HubSpot account,
end-to-end — that needs a real token. So treat the API code as "this is how you'd
build it," and do one live run (Steps 1–5 above) to confirm it works against your
actual data before relying on it. If something there needs adjusting, the faked
tests in `test_api.py` are the place to encode what you learn.
```

- [ ] **Step 4: Update CLAUDE.md.** In `CLAUDE.md`:

(a) In the "Common commands" section, after the `python pull_contacts.py` line/comment, add a line:

```
# Explore the pulled data (reads contacts.db; run pull_contacts.py first)
python report.py
```

(b) In the "Architecture (the big picture)" section, in the "Two outputs, different semantics" bullet, append: `` `write_sqlite` returns the total number of rows now in the table, which `main` passes to `print_summary` so the summary distinguishes the accumulating DB total from the per-run CSV count. ``

(c) Add a new bullet right after that one:

```markdown
- **`report.py` is a separate, read-only reader.** It opens `contacts.db` and prints
  example aggregate queries (`build_report` returns a dict; `print_report`/`main` display
  it). It deliberately lives outside `pull_contacts.py` to keep the pull script focused.
```

(d) Add a new bullet to the same list capturing test layout and the end-to-end gap:

```markdown
- **Tests, and the one gap.** `test_mapping.py` (map_contact), `test_database.py`
  (write_sqlite + summary), `test_report.py` (report queries), and `test_api.py` (the
  network helpers, with `requests.request` and `time.sleep` monkeypatched — no live
  account needed). The live HubSpot path has **not** been exercised end-to-end against a
  real token yet; treat the API code as reference until validated with a real run.
```

- [ ] **Step 5: Sanity-check and commit.**
Run: `python -m pytest -v`
Expected: all pass (docs only — sanity check).

```bash
git add README.md CLAUDE.md
git commit -m "docs: document report.py and what's verified vs not-yet-end-to-end"
```

---

## Self-Review

**1. Spec coverage:**
- "Saved N row(s)" wording nuance → Task A (write_sqlite returns count, print_summary db_total, main threads it). ✓
- Network function tests → Task B (`test_api.py`, 12 tests, faked HTTP + sleep). ✓
- Query/report demo → Task C (`report.py` + `test_report.py`). ✓
- Document the end-to-end gap honestly + report.py usage + updated sample output → Task D. ✓

**2. Placeholder scan:** No TBD/TODO; every code step has complete code. ✓

**3. Type consistency:** `write_sqlite(rows, path) -> int`; `print_summary(rows, csv_path, db_path, db_total=None)`; `main` uses `db_total = write_sqlite(rows)` then `print_summary(rows, db_total=db_total)`; `report.build_report(path) -> dict` with keys `total_contacts`, `contacts_with_a_company`, `top_company_domains` (list of (domain, count)), `most_connected_contacts` (list of (name, count)); `print_report` consumes those exact keys; `test_report.py` asserts on them. Consistent. ✓
