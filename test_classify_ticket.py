"""Tests for classify_ticket.py: the pure prompt/parsing functions,
classify_ticket() with a faked Claude response, and the HubSpot read/write
helpers with HTTP faked. No live account or ANTHROPIC_API_KEY needed.
"""

import pytest

import classify_ticket
from classify_ticket import (
    ClassifyError,
    build_prompt,
    classify_ticket as run_classify,
    get_ticket,
    parse_classification,
    write_classification_to_ticket,
)


# --- build_prompt / parse_classification (pure) ------------------------------

def test_build_prompt_includes_subject_and_body():
    prompt = build_prompt("Login broken", "Can't log in on Safari")
    assert "Login broken" in prompt
    assert "Can't log in on Safari" in prompt


def test_build_prompt_fills_in_blanks():
    prompt = build_prompt("", "")
    assert "(no subject)" in prompt
    assert "(no body)" in prompt


def test_parse_classification_reads_clean_json():
    result = parse_classification('{"priority": "HIGH", "category": "Login bug"}')
    assert result == {"priority": "HIGH", "category": "Login bug"}


def test_parse_classification_strips_code_fence():
    result = parse_classification('```json\n{"priority": "low", "category": "Billing"}\n```')
    assert result == {"priority": "LOW", "category": "Billing"}


def test_parse_classification_rejects_bad_json():
    with pytest.raises(ClassifyError):
        parse_classification("not json at all")


def test_parse_classification_rejects_unknown_priority():
    with pytest.raises(ClassifyError):
        parse_classification('{"priority": "URGENT", "category": "x"}')


def test_parse_classification_rejects_missing_category():
    with pytest.raises(ClassifyError):
        parse_classification('{"priority": "LOW", "category": ""}')


# --- classify_ticket() with a faked Claude client -----------------------------

class FakeTextBlock:
    type = "text"

    def __init__(self, text):
        self.text = text


class FakeThinkingBlock:
    type = "thinking"
    thinking = "hmm, let me think"


class FakeResponse:
    def __init__(self, content):
        self.content = content


class FakeMessagesAPI:
    def __init__(self, reply_text):
        self.reply_text = reply_text
        self.calls = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        return FakeResponse([FakeThinkingBlock(), FakeTextBlock(self.reply_text)])


class FakeClient:
    def __init__(self, reply_text):
        self.messages = FakeMessagesAPI(reply_text)


def test_classify_ticket_parses_the_fake_response():
    client = FakeClient('{"priority": "HIGH", "category": "Login bug"}')

    result = run_classify(client, "Login broken", "Can't log in")

    assert result == {"priority": "HIGH", "category": "Login bug"}
    sent_prompt = client.messages.calls[0]["messages"][0]["content"]
    assert "Login broken" in sent_prompt


def test_classify_ticket_ignores_leading_thinking_blocks():
    # Regression check: response.content can carry a "thinking" block before
    # the "text" block — classify_ticket must skip it, not choke on it.
    client = FakeClient('{"priority": "LOW", "category": "Feature request"}')
    result = run_classify(client, "Add dark mode", "Would like a dark theme")
    assert result["priority"] == "LOW"


# --- HubSpot read/write helpers (HTTP faked) ----------------------------------

class FakeHttpResponse:
    def __init__(self, status_code=200, json_data=None, text=""):
        self.status_code = status_code
        self._json = json_data if json_data is not None else {}
        self.text = text

    @property
    def ok(self):
        return 200 <= self.status_code < 300

    def json(self):
        return self._json


def test_get_ticket_returns_parsed_json(monkeypatch):
    monkeypatch.setattr(
        classify_ticket.requests,
        "get",
        lambda *a, **k: FakeHttpResponse(json_data={"id": "1", "properties": {"subject": "x"}}),
    )
    ticket = get_ticket("token", "1")
    assert ticket["properties"]["subject"] == "x"


def test_get_ticket_raises_friendly_error_on_404(monkeypatch):
    monkeypatch.setattr(classify_ticket.requests, "get", lambda *a, **k: FakeHttpResponse(status_code=404))
    with pytest.raises(ClassifyError) as exc:
        get_ticket("token", "999")
    assert "999" in str(exc.value)


def test_write_classification_to_ticket_patches_both_properties(monkeypatch):
    calls = []

    def fake_patch(url, headers=None, json=None, timeout=None):
        calls.append((url, json))
        return FakeHttpResponse()

    monkeypatch.setattr(classify_ticket.requests, "patch", fake_patch)

    write_classification_to_ticket("token", "123", {"priority": "HIGH", "category": "Login bug"})

    assert calls[0][1]["properties"]["hs_ticket_priority"] == "HIGH"
    assert calls[0][1]["properties"]["ai_category"] == "Login bug"


def test_write_classification_gives_friendly_error_when_property_missing(monkeypatch):
    monkeypatch.setattr(
        classify_ticket.requests,
        "patch",
        lambda *a, **k: FakeHttpResponse(status_code=400, text="Property values were not valid: ai_category"),
    )

    with pytest.raises(ClassifyError) as exc:
        write_classification_to_ticket("token", "123", {"priority": "HIGH", "category": "x"})

    assert "Create it first" in str(exc.value)
