"""Tests for the settings read from .env (load_token / load_max_contacts).

load_dotenv is stubbed out so a real .env on this machine can't leak into the tests.
"""

import pytest

import pull_contacts
from pull_contacts import HubSpotError, load_max_contacts, load_token


@pytest.fixture(autouse=True)
def no_dotenv(monkeypatch):
    monkeypatch.setattr(pull_contacts, "load_dotenv", lambda *args, **kwargs: None)


def test_load_max_contacts_defaults_when_unset(monkeypatch):
    monkeypatch.delenv("MAX_CONTACTS", raising=False)
    assert load_max_contacts() == pull_contacts.MAX_CONTACTS


def test_load_max_contacts_reads_a_number(monkeypatch):
    monkeypatch.setenv("MAX_CONTACTS", " 500 ")
    assert load_max_contacts() == 500


def test_load_max_contacts_blank_means_default(monkeypatch):
    monkeypatch.setenv("MAX_CONTACTS", "")
    assert load_max_contacts() == pull_contacts.MAX_CONTACTS


@pytest.mark.parametrize("bad", ["abc", "0", "-5", "1.5"])
def test_load_max_contacts_rejects_bad_values(monkeypatch, bad):
    monkeypatch.setenv("MAX_CONTACTS", bad)
    with pytest.raises(HubSpotError) as exc:
        load_max_contacts()
    assert "MAX_CONTACTS" in str(exc.value)


def test_load_token_strips_whitespace(monkeypatch):
    monkeypatch.setenv("HUBSPOT_TOKEN", "  abc  ")
    assert load_token() == "abc"
