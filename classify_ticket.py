"""Ask Claude to suggest a priority and category for a support ticket, then
write both back onto the ticket as HubSpot properties.

Two ways to give it a ticket to classify:

    python classify_ticket.py --ticket-id 12345
        Looks up ticket 12345 in HubSpot, classifies it, and writes the
        result back onto that same ticket.

    python classify_ticket.py --subject "..." --body "..."
        Classifies the text you pass in and just prints the result — there's
        no HubSpot ticket to attach it to, so nothing gets written anywhere.
        Handy for testing without a HubSpot token at all (still needs
        ANTHROPIC_API_KEY).

Before running --ticket-id for the first time, create ONE custom property in
HubSpot. The built-in priority field already fits (hs_ticket_priority ships
with LOW/MEDIUM/HIGH as options), but there's no built-in free-text category
field, so:

    1. Click the gear icon (Settings) -> Objects -> Tickets -> Properties.
    2. Click "Create property".
    3. Object type: Ticket. Label: "AI Category". Field type: Single-line text.
    4. Click Create.

Labeling it "AI Category" makes HubSpot generate the internal name
`ai_category`, which is what this script writes to.

Needs the crm.objects.tickets.read and crm.objects.tickets.write scopes on
your Private App, plus ANTHROPIC_API_KEY in .env (read the same way
HUBSPOT_TOKEN is).
"""

import argparse
import json
import os
import sys

import requests
from anthropic import Anthropic
from dotenv import load_dotenv

HUBSPOT_API_BASE = "https://api.hubapi.com"
ANTHROPIC_MODEL = "claude-opus-5"

# --- The prompt we send to Claude -------------------------------------------
# Kept short, readable, and in one place: give it a ticket's subject and
# body, and ask for two things back as a small JSON object — how urgent it
# is, and a short label for what kind of issue it is.
CLASSIFY_PROMPT = """You are triaging an incoming customer support ticket.

Subject: {subject}
Body: {body}

Decide two things:
1. priority - how urgent this is: LOW, MEDIUM, or HIGH.
2. category - a short (2-4 word) label for the kind of issue, e.g.
   "Billing question", "Login bug", "Feature request".

Reply with ONLY a JSON object in exactly this shape, nothing else:
{{"priority": "LOW|MEDIUM|HIGH", "category": "..."}}
"""


class ClassifyError(Exception):
    """A problem we can explain to a human (bad response, missing token, etc.)."""


# --- Talking to Claude -------------------------------------------------------

def build_prompt(subject, body):
    """Fill in CLASSIFY_PROMPT. Pure — no network call — so easy to test."""
    return CLASSIFY_PROMPT.format(
        subject=subject or "(no subject)", body=body or "(no body)"
    )


def parse_classification(text):
    """Turn Claude's reply text into a {"priority", "category"} dict.

    Pure — no network call. Claude sometimes wraps JSON in a code fence even
    when asked not to, so we strip that off before parsing.
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        cleaned = cleaned.strip("`")
        if cleaned.startswith("json"):
            cleaned = cleaned[4:]
        cleaned = cleaned.strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError as error:
        raise ClassifyError(f"Claude's reply wasn't valid JSON: {text!r}") from error

    priority = str(data.get("priority", "")).strip().upper()
    category = str(data.get("category", "")).strip()

    if priority not in {"LOW", "MEDIUM", "HIGH"}:
        raise ClassifyError(f"Claude returned an unexpected priority: {priority!r}")
    if not category:
        raise ClassifyError("Claude didn't return a category.")

    return {"priority": priority, "category": category}


def classify_ticket(client, subject, body):
    """Ask Claude to classify one ticket. Returns {"priority", "category"}."""
    response = client.messages.create(
        model=ANTHROPIC_MODEL,
        max_tokens=256,
        # Low effort: this is a small classification task, not a hard
        # reasoning problem, so we don't need Claude to think for long.
        output_config={"effort": "low"},
        messages=[{"role": "user", "content": build_prompt(subject, body)}],
    )
    text = next(block.text for block in response.content if block.type == "text")
    return parse_classification(text)


# --- Talking to HubSpot ------------------------------------------------------

def _headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def get_ticket(token, ticket_id):
    """Fetch one ticket's subject and body ("content") from HubSpot."""
    response = requests.get(
        f"{HUBSPOT_API_BASE}/crm/v3/objects/tickets/{ticket_id}",
        headers=_headers(token),
        params={"properties": "subject,content"},
        timeout=30,
    )
    if response.status_code == 404:
        raise ClassifyError(f"No ticket with id {ticket_id} found in HubSpot.")
    if not response.ok:
        raise ClassifyError(
            f"HubSpot returned an error ({response.status_code}): {response.text[:200]}"
        )
    return response.json()


def write_classification_to_ticket(token, ticket_id, classification):
    """PATCH the suggested priority + category back onto the ticket.

    Priority goes on the built-in hs_ticket_priority field (it already ships
    with LOW/MEDIUM/HIGH as options). Category goes on the custom
    ai_category property — see the module docstring for how to create it in
    HubSpot before running this for the first time.
    """
    response = requests.patch(
        f"{HUBSPOT_API_BASE}/crm/v3/objects/tickets/{ticket_id}",
        headers=_headers(token),
        json={
            "properties": {
                "hs_ticket_priority": classification["priority"],
                "ai_category": classification["category"],
            }
        },
        timeout=30,
    )
    if response.status_code == 400 and "ai_category" in response.text:
        raise ClassifyError(
            "HubSpot rejected the write — 'ai_category' probably doesn't exist "
            "yet. Create it first (see the instructions at the top of this file)."
        )
    if not response.ok:
        raise ClassifyError(
            f"HubSpot returned an error ({response.status_code}): {response.text[:200]}"
        )


# --- Configuration ------------------------------------------------------------

def load_hubspot_token():
    """Load the HubSpot token from a local .env file (or the environment)."""
    load_dotenv()
    return os.environ.get("HUBSPOT_TOKEN", "").strip()


def load_anthropic_key():
    """Load the Anthropic API key from .env, the same way HUBSPOT_TOKEN is read."""
    load_dotenv()
    return os.environ.get("ANTHROPIC_API_KEY", "").strip()


# --- The overall flow ---------------------------------------------------------

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--ticket-id",
        help="Pull this ticket from HubSpot, classify it, and write the result back.",
    )
    parser.add_argument(
        "--subject",
        help="Classify this subject text directly (no HubSpot lookup or write-back).",
    )
    parser.add_argument("--body", default="", help="Body text to go with --subject.")
    args = parser.parse_args()

    if not args.ticket_id and not args.subject:
        parser.error("Pass either --ticket-id or --subject.")

    anthropic_key = load_anthropic_key()
    if not anthropic_key:
        print("No ANTHROPIC_API_KEY found.")
        print("Add ANTHROPIC_API_KEY=your-key-here to .env, the same way HUBSPOT_TOKEN is set.")
        sys.exit(1)
    client = Anthropic(api_key=anthropic_key)

    try:
        if args.ticket_id:
            hubspot_token = load_hubspot_token()
            if not hubspot_token or hubspot_token == "paste-your-private-app-token-here":
                print("No HUBSPOT_TOKEN found. Copy .env.example to .env and paste your token.")
                sys.exit(1)

            print(f"Fetching ticket {args.ticket_id} from HubSpot...")
            ticket = get_ticket(hubspot_token, args.ticket_id)
            props = ticket.get("properties", {})
            subject, body = props.get("subject", ""), props.get("content", "")

            print(f"Asking Claude to classify: {subject!r}...")
            classification = classify_ticket(client, subject, body)
            print(f"Suggested priority: {classification['priority']}")
            print(f"Suggested category: {classification['category']}")

            print("Writing the result back onto the ticket...")
            write_classification_to_ticket(hubspot_token, args.ticket_id, classification)
            print("Done.")
        else:
            print("Asking Claude to classify the text you gave...")
            classification = classify_ticket(client, args.subject, args.body)
            print(f"Suggested priority: {classification['priority']}")
            print(f"Suggested category: {classification['category']}")
            print("(no --ticket-id given, so nothing was written to HubSpot)")
    except ClassifyError as error:
        print(f"\n{error}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
