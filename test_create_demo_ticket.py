"""Tests for create_demo_ticket.py: the payload it builds, the dry-run vs
--confirm behavior, and the HubSpot POST call (HTTP faked). No live account
needed.
"""

import pytest

import create_demo_ticket
from create_demo_ticket import DEMO_TICKET_PROPERTIES, HubSpotError, build_ticket_payload, create_ticket


class FakeResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}
        self.text = text

    @property
    def ok(self):
        return 200 <= self.status_code < 300

    def json(self):
        return self._json


def test_build_ticket_payload_wraps_properties():
    assert build_ticket_payload() == {"properties": DEMO_TICKET_PROPERTIES}


def test_create_ticket_posts_payload_and_returns_result(monkeypatch):
    calls = []

    def fake_post(url, headers=None, json=None, timeout=None):
        calls.append((url, headers, json))
        return FakeResponse(json_data={"id": "999", "properties": json["properties"]})

    monkeypatch.setattr(create_demo_ticket.requests, "post", fake_post)

    result = create_ticket("token", build_ticket_payload())

    assert result["id"] == "999"
    assert calls[0][2] == build_ticket_payload()
    assert "tickets" in calls[0][0]


def test_create_ticket_raises_on_401(monkeypatch):
    monkeypatch.setattr(create_demo_ticket.requests, "post", lambda *a, **k: FakeResponse(status_code=401))
    with pytest.raises(HubSpotError) as exc:
        create_ticket("token", build_ticket_payload())
    assert "401" in str(exc.value)


def test_create_ticket_raises_on_403_mentions_write_scope(monkeypatch):
    monkeypatch.setattr(create_demo_ticket.requests, "post", lambda *a, **k: FakeResponse(status_code=403))
    with pytest.raises(HubSpotError) as exc:
        create_ticket("token", build_ticket_payload())
    assert "crm.objects.tickets.write" in str(exc.value)


def test_dry_run_by_default_makes_no_network_call(monkeypatch, capsys):
    calls = []
    monkeypatch.setattr(create_demo_ticket.requests, "post", lambda *a, **k: calls.append(1))
    monkeypatch.setattr(create_demo_ticket.sys, "argv", ["create_demo_ticket.py"])

    create_demo_ticket.main()

    assert calls == []
    assert "Dry run only" in capsys.readouterr().out


def test_confirm_flag_calls_create_ticket(monkeypatch, capsys):
    monkeypatch.setattr(create_demo_ticket.sys, "argv", ["create_demo_ticket.py", "--confirm"])
    monkeypatch.setattr(create_demo_ticket, "load_token", lambda: "fake-token")
    monkeypatch.setattr(create_demo_ticket, "create_ticket", lambda token, payload: {"id": "42"})

    create_demo_ticket.main()

    assert "Created ticket 42" in capsys.readouterr().out


def test_confirm_flag_without_token_exits(monkeypatch, capsys):
    monkeypatch.setattr(create_demo_ticket.sys, "argv", ["create_demo_ticket.py", "--confirm"])
    monkeypatch.setattr(create_demo_ticket, "load_token", lambda: "")

    with pytest.raises(SystemExit):
        create_demo_ticket.main()

    assert "No HUBSPOT_TOKEN found" in capsys.readouterr().out
