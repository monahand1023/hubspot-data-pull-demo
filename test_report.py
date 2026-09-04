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


def test_build_report_handles_empty_database(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([], db)  # creates the table, no rows

    report = build_report(db)

    assert report["total_contacts"] == 0
    assert report["contacts_with_a_company"] == 0
    assert report["top_company_domains"] == []
    assert report["most_connected_contacts"] == []
    assert report["last_pull_at"] is None
    assert report["missing_from_last_pull"] == 0


def test_build_report_counts_contacts_missing_from_latest_pull(tmp_path):
    db = tmp_path / "t.db"
    write_sqlite([_row("1"), _row("2")], db, pulled_at="2026-09-01T00:00:00+00:00")
    write_sqlite([_row("2")], db, pulled_at="2026-09-02T00:00:00+00:00")  # "1" gone from HubSpot

    report = build_report(db)

    assert report["last_pull_at"] == "2026-09-02T00:00:00+00:00"
    assert report["missing_from_last_pull"] == 1
