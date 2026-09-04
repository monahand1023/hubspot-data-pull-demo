import sqlite3
from datetime import datetime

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
    assert set(rows[0].keys()) == set(FIELDNAMES) | {"last_pulled_at"}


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
    assert write_sqlite([], db) == 0  # empty pull -> zero total

    assert _read_all(db) == []  # table exists, no rows


def test_print_summary_mentions_both_outputs(capsys):
    from pull_contacts import print_summary

    print_summary([], "contacts.csv", "contacts.db")

    out = capsys.readouterr().out
    assert "contacts.csv" in out
    assert "contacts.db" in out
    assert "Upserted" in out  # fallback wording when db_total is omitted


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
    assert "2 pulled this run" in out  # current pull count shown


def test_print_summary_shows_only_the_first_ten_contacts(capsys):
    from pull_contacts import print_summary

    rows = [_row(str(i), first_name=f"Person{i}") for i in range(12)]
    print_summary(rows, "contacts.csv", "contacts.db", db_total=12)

    out = capsys.readouterr().out
    assert "Person0 " in out and "Person9 " in out
    assert "Person10 " not in out
    assert "...and 2 more" in out


def test_print_summary_shows_everyone_when_ten_or_fewer(capsys):
    from pull_contacts import print_summary

    rows = [_row(str(i), first_name=f"Person{i}") for i in range(10)]
    print_summary(rows, "contacts.csv", "contacts.db", db_total=10)

    out = capsys.readouterr().out
    assert "Person9 " in out
    assert "more" not in out


def test_last_pulled_at_is_stamped_on_every_upsert(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([_row("1")], db, pulled_at="2026-09-01T10:00:00+00:00")
    write_sqlite([_row("2")], db, pulled_at="2026-09-02T10:00:00+00:00")
    write_sqlite([_row("1")], db, pulled_at="2026-09-03T10:00:00+00:00")  # seen again

    rows = {r["contact_id"]: r for r in _read_all(db)}
    assert rows["1"]["last_pulled_at"] == "2026-09-03T10:00:00+00:00"  # refreshed
    assert rows["2"]["last_pulled_at"] == "2026-09-02T10:00:00+00:00"  # untouched


def test_last_pulled_at_defaults_to_now_in_utc(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([_row("1")], db)

    stamp = _read_all(db)[0]["last_pulled_at"]
    assert stamp.endswith("+00:00")
    datetime.fromisoformat(stamp)  # parses as a real timestamp


def test_older_database_without_the_column_is_upgraded_in_place(tmp_path):
    db = tmp_path / "t.db"
    # Build a contacts.db the way the script did before last_pulled_at existed.
    connection = sqlite3.connect(db)
    connection.execute(
        "CREATE TABLE contacts (contact_id TEXT PRIMARY KEY, first_name TEXT, last_name TEXT, "
        "email TEXT, phone TEXT, company_count INTEGER, company_names TEXT, primary_company_domain TEXT)"
    )
    connection.execute(
        "INSERT INTO contacts VALUES ('old', 'Old', 'Timer', 'old@example.com', '', 0, '', '')"
    )
    connection.commit()
    connection.close()

    write_sqlite([_row("1")], db, pulled_at="2026-09-03T10:00:00+00:00")

    rows = {r["contact_id"]: r for r in _read_all(db)}
    assert rows["old"]["last_pulled_at"] is None  # kept; never seen by the new code
    assert rows["1"]["last_pulled_at"] == "2026-09-03T10:00:00+00:00"
