"""Tests for pull_tickets.py: the pure mapping functions, the HubSpot API
helpers (HTTP faked), and the CSV/SQLite output. Same pattern as
test_mapping.py / test_api.py / test_csv.py / test_database.py for
pull_contacts.py — no live account needed.
"""

import csv
import sqlite3

import pytest

import pull_tickets
from pull_tickets import (
    FIELDNAMES,
    HubSpotError,
    batch_read_contacts,
    contact_ids_from_ticket,
    list_tickets,
    map_ticket,
    write_csv,
    write_sqlite,
)


# --- map_ticket / contact_ids_from_ticket (pure) -----------------------------

def test_maps_ticket_with_a_contact():
    ticket = {
        "id": "1",
        "properties": {
            "subject": "Can't log in",
            "hs_pipeline": "0",
            "hs_pipeline_stage": "1",
            "hs_ticket_priority": "HIGH",
        },
        "contact_ids": ["501"],
    }
    contacts_by_id = {
        "501": {
            "id": "501",
            "properties": {"firstname": "Ada", "lastname": "Lovelace", "email": "ada@example.com"},
        },
    }

    row = map_ticket(ticket, contacts_by_id)

    assert row == {
        "ticket_id": "1",
        "subject": "Can't log in",
        "pipeline": "0",
        "pipeline_stage": "1",
        "priority": "HIGH",
        "contact_id": "501",
        "contact_name": "Ada Lovelace",
        "contact_email": "ada@example.com",
    }


def test_maps_ticket_with_no_contact():
    ticket = {"id": "2", "properties": {"subject": "Billing question"}, "contact_ids": []}

    row = map_ticket(ticket, {})

    assert row["contact_id"] == ""
    assert row["contact_name"] == ""
    assert row["contact_email"] == ""


def test_ticket_reports_only_first_contact():
    ticket = {"id": "3", "properties": {"subject": "x"}, "contact_ids": ["601", "602"]}
    contacts_by_id = {
        "602": {
            "id": "602",
            "properties": {"firstname": "Second", "lastname": "Contact", "email": "second@example.com"},
        },
    }

    row = map_ticket(ticket, contacts_by_id)

    assert row["contact_id"] == "601"  # first id used, even though it's missing from the map
    assert row["contact_name"] == ""   # missing contact contributes nothing
    assert row["contact_email"] == ""


def test_contact_ids_from_ticket_dedupes_and_keeps_order():
    ticket = {
        "id": "1",
        "associations": {
            "contacts": {
                "results": [
                    {"id": "501", "type": "ticket_to_contact"},
                    {"id": "501", "type": "ticket_to_contact_unlabeled"},
                    {"id": 502, "type": "ticket_to_contact_unlabeled"},
                ]
            }
        },
    }
    assert contact_ids_from_ticket(ticket) == ["501", "502"]


def test_contact_ids_from_ticket_with_no_associations():
    assert contact_ids_from_ticket({"id": "2"}) == []
    assert contact_ids_from_ticket({"id": "3", "associations": None}) == []


# --- HubSpot API helpers (HTTP faked) ----------------------------------------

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
    monkeypatch.setattr(pull_tickets.time, "sleep", lambda *args: None)


def _patch_requests(monkeypatch, responses):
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

    monkeypatch.setattr(pull_tickets.requests, "request", fake)
    return calls


def test_list_tickets_pages_until_no_more(monkeypatch):
    page1 = FakeResponse(json_data={
        "results": [{"id": str(i)} for i in range(100)],
        "paging": {"next": {"after": "100"}},
    })
    page2 = FakeResponse(json_data={"results": [{"id": str(i)} for i in range(100, 120)]})
    calls = _patch_requests(monkeypatch, [page1, page2])

    tickets = list_tickets("token", max_tickets=1000)

    assert len(tickets) == 120
    _, _, first_kwargs = calls[0]
    assert first_kwargs["params"]["associations"] == "contacts"


def test_list_tickets_respects_max_tickets(monkeypatch):
    page1 = FakeResponse(json_data={
        "results": [{"id": str(i)} for i in range(100)],
        "paging": {"next": {"after": "100"}},
    })
    calls = _patch_requests(monkeypatch, [page1])

    tickets = list_tickets("token", max_tickets=10)

    assert len(tickets) == 10
    assert len(calls) == 1


def test_batch_read_contacts_returns_map(monkeypatch):
    resp = FakeResponse(json_data={"results": [
        {"id": "501", "properties": {"firstname": "Ada", "lastname": "Lovelace", "email": "ada@example.com"}},
    ]})
    _patch_requests(monkeypatch, [resp])

    result = batch_read_contacts("token", ["501", "501"])  # duplicate collapses

    assert set(result.keys()) == {"501"}


def test_batch_read_contacts_chunks_over_100(monkeypatch):
    ids = [str(i) for i in range(150)]  # -> 2 chunks: 100, 50

    def handler(method, url, **kwargs):
        inputs = kwargs["json"]["inputs"]
        return FakeResponse(json_data={"results": [
            {"id": item["id"], "properties": {"firstname": "X", "lastname": "Y", "email": ""}}
            for item in inputs
        ]})

    calls = _patch_requests(monkeypatch, handler)

    result = batch_read_contacts("token", ids)

    assert len(result) == 150
    assert len(calls) == 2


def test_batch_read_contacts_empty_input_makes_no_calls(monkeypatch):
    calls = _patch_requests(monkeypatch, [])
    assert batch_read_contacts("token", []) == {}
    assert calls == []


def test_request_raises_on_403_mentions_tickets_scope(monkeypatch):
    _patch_requests(monkeypatch, [FakeResponse(status_code=403)])
    with pytest.raises(HubSpotError) as exc:
        list_tickets("token", max_tickets=1)
    assert "crm.objects.tickets.read" in str(exc.value)


# --- CSV / SQLite output ------------------------------------------------------

def _row(ticket_id, **overrides):
    base = {
        "ticket_id": ticket_id,
        "subject": "Can't log in",
        "pipeline": "0",
        "pipeline_stage": "1",
        "priority": "HIGH",
        "contact_id": "501",
        "contact_name": "Ada Lovelace",
        "contact_email": "ada@example.com",
    }
    base.update(overrides)
    return base


def test_write_csv_round_trips_header_and_rows(tmp_path):
    path = tmp_path / "tickets.csv"
    write_csv([_row("1"), _row("2", subject="Billing question")], path)

    with open(path, newline="", encoding="utf-8-sig") as handle:
        rows = list(csv.DictReader(handle))

    assert list(rows[0].keys()) == FIELDNAMES
    assert rows[1]["subject"] == "Billing question"


def test_write_sqlite_upserts_and_accumulates(tmp_path):
    db = tmp_path / "t.db"
    assert write_sqlite([_row("1")], db) == 1
    assert write_sqlite([_row("1", priority="LOW"), _row("2")], db) == 2

    connection = sqlite3.connect(db)
    connection.row_factory = sqlite3.Row
    rows = {r["ticket_id"]: r for r in connection.execute("SELECT * FROM tickets")}
    connection.close()

    assert rows["1"]["priority"] == "LOW"  # updated, not duplicated
    assert set(rows["1"].keys()) == set(FIELDNAMES) | {"last_pulled_at"}
