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
    monkeypatch.setattr(pull_contacts.time, "sleep", lambda *args: None)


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
        FakeResponse(status_code=429, headers={"Retry-After": "2"}),
        FakeResponse(status_code=200, json_data={"ok": True}),
    ])
    assert _request("GET", "http://x", "token") == {"ok": True}
    assert len(calls) == 2  # retried once after the 429


def test_request_gives_up_after_repeated_429(monkeypatch):
    _patch_requests(monkeypatch, lambda *a, **k: FakeResponse(status_code=429))
    with pytest.raises(HubSpotError) as exc:
        _request("GET", "http://x", "token", max_retries=3)
    assert "rate-limiting" in str(exc.value).lower()


def test_request_backs_off_longer_each_429_when_no_retry_after(monkeypatch):
    waits = []
    monkeypatch.setattr(pull_contacts.time, "sleep", waits.append)
    _patch_requests(monkeypatch, [
        FakeResponse(status_code=429),
        FakeResponse(status_code=429),
        FakeResponse(status_code=429),
        FakeResponse(status_code=200, json_data={"ok": True}),
    ])

    assert _request("GET", "http://x", "token") == {"ok": True}
    assert waits == [1, 2, 4]  # doubles each time HubSpot says "slow down"


def test_request_honours_retry_after_header(monkeypatch):
    waits = []
    monkeypatch.setattr(pull_contacts.time, "sleep", waits.append)
    _patch_requests(monkeypatch, [
        FakeResponse(status_code=429, headers={"Retry-After": "7"}),
        FakeResponse(status_code=200, json_data={}),
    ])

    _request("GET", "http://x", "token")
    assert waits == [7]


def test_request_default_allows_five_attempts(monkeypatch):
    calls = _patch_requests(monkeypatch, lambda *a, **k: FakeResponse(status_code=429))
    with pytest.raises(HubSpotError):
        _request("GET", "http://x", "token")
    assert len(calls) == 5


def test_request_raises_on_other_error(monkeypatch):
    _patch_requests(monkeypatch, [FakeResponse(status_code=500, text="boom")])
    with pytest.raises(HubSpotError) as exc:
        _request("GET", "http://x", "token")
    assert "500" in str(exc.value)
    assert "boom" in str(exc.value)  # response body text is surfaced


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
    calls = _patch_requests(monkeypatch, [page1, page2])

    contacts = list_contacts("token", max_contacts=1000)

    assert len(contacts) == 150
    assert contacts[0]["id"] == "0"
    assert contacts[-1]["id"] == "149"
    _, _, second_kwargs = calls[1]
    assert second_kwargs["params"]["after"] == "100"  # cursor forwarded to page 2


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


def test_batch_read_companies_empty_input_makes_no_calls(monkeypatch):
    calls = _patch_requests(monkeypatch, [])
    assert batch_read_companies("token", []) == {}
    assert calls == []  # no API calls for an empty id list
