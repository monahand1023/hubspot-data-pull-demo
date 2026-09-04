"""Tests for write_csv (the contacts.csv output)."""

import csv

from pull_contacts import FIELDNAMES, write_csv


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


def test_csv_starts_with_utf8_bom_so_excel_reads_accents(tmp_path):
    path = tmp_path / "contacts.csv"
    write_csv([_row("1", first_name="José")], path)

    raw = path.read_bytes()
    assert raw.startswith(b"\xef\xbb\xbf")  # the UTF-8 marker Excel looks for
    assert "José".encode("utf-8") in raw


def test_csv_round_trips_header_and_rows(tmp_path):
    path = tmp_path / "contacts.csv"
    write_csv([_row("1"), _row("2", email="b@example.com")], path)

    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))

    assert list(rows[0].keys()) == FIELDNAMES
    assert [r["contact_id"] for r in rows] == ["1", "2"]
    assert rows[1]["email"] == "b@example.com"


def test_empty_pull_writes_header_only(tmp_path):
    path = tmp_path / "contacts.csv"
    write_csv([], path)

    with open(path, newline="", encoding="utf-8-sig") as handle:
        lines = handle.read().splitlines()

    assert lines == [",".join(FIELDNAMES)]
