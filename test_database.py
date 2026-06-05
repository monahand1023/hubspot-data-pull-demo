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


def test_print_summary_mentions_both_outputs(capsys):
    from pull_contacts import print_summary

    print_summary([], "contacts.csv", "contacts.db")

    out = capsys.readouterr().out
    assert "contacts.csv" in out
    assert "contacts.db" in out
