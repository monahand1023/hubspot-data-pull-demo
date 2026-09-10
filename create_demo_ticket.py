"""Create ONE test ticket in your HubSpot account, so pull_tickets.py has
something real to pull back.

This is the one script in this repo that WRITES to HubSpot — everything else
only reads. Two rules keep that contained:

  1. Nothing happens unless you pass --confirm. Without it, this prints
     exactly what it would send and stops (a "dry run").
  2. This script only ever creates ONE new ticket. There is no code path
     here that updates or deletes anything that already exists in your
     account — creating is the only HubSpot call it makes.

Usage:
    python create_demo_ticket.py            # dry run — prints, creates nothing
    python create_demo_ticket.py --confirm   # actually creates the ticket

Needs the crm.objects.tickets.write scope on your Private App.
"""

import os
import sys

import requests
from dotenv import load_dotenv

HUBSPOT_API_BASE = "https://api.hubapi.com"

# The one ticket this script ever creates. Written as a realistic-looking
# support request so pull_tickets.py and classify_ticket.py have something
# meaningful to work with.
#
# hs_pipeline/hs_pipeline_stage below are the default IDs for a brand-new
# HubSpot account's default "Support Pipeline" -> "New" stage. If HubSpot
# rejects these, open Settings -> Objects -> Tickets -> Pipelines and use
# the IDs shown there instead.
DEMO_TICKET_PROPERTIES = {
    "subject": "Login button doesn't respond on mobile Safari",
    "content": (
        "Customer says tapping the 'Log In' button on the mobile site does "
        "nothing in Safari on iOS. Works fine in Chrome. They've cleared "
        "their cache and reinstalled with no luck, and it's blocking them "
        "from reaching their account before a client meeting tomorrow."
    ),
    "hs_pipeline": "0",
    "hs_pipeline_stage": "1",
    "hs_ticket_priority": "HIGH",
}


class HubSpotError(Exception):
    """A problem we can explain to a human (bad token, missing scope, etc.)."""


def _headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def build_ticket_payload():
    """The request body we'll send to HubSpot.

    A pure function — no network calls — so it's easy to test and easy to
    print during a dry run.
    """
    return {"properties": DEMO_TICKET_PROPERTIES}


def create_ticket(token, payload):
    """POST the payload to HubSpot and return the created ticket record."""
    try:
        response = requests.post(
            f"{HUBSPOT_API_BASE}/crm/v3/objects/tickets",
            headers=_headers(token),
            json=payload,
            timeout=30,
        )
    except requests.RequestException as error:
        raise HubSpotError(f"Could not reach HubSpot: {error}") from error

    if response.status_code == 401:
        raise HubSpotError(
            "HubSpot rejected your token (401). Recreate your Private App "
            "token and update .env — see README, Step 1."
        )
    if response.status_code == 403:
        raise HubSpotError(
            "Your Private App is missing a scope (403). Add "
            "'crm.objects.tickets.write', then run it again."
        )
    if not response.ok:
        raise HubSpotError(
            f"HubSpot returned an error ({response.status_code}): {response.text[:200]}"
        )
    return response.json()


# --- Configuration ----------------------------------------------------------

def load_token():
    """Load the HubSpot token from a local .env file (or the environment)."""
    load_dotenv()
    return os.environ.get("HUBSPOT_TOKEN", "").strip()


# --- The overall flow -------------------------------------------------------

def main():
    confirm = "--confirm" in sys.argv[1:]
    payload = build_ticket_payload()

    print("This will create ONE ticket in your HubSpot account:\n")
    for key, value in payload["properties"].items():
        print(f"  {key}: {value}")

    if not confirm:
        print("\nDry run only — nothing was created.")
        print("Re-run with --confirm to actually create this ticket.")
        return

    token = load_token()
    if not token or token == "paste-your-private-app-token-here":
        print("\nNo HUBSPOT_TOKEN found.")
        print("Copy .env.example to .env and paste your Private App token.")
        print("See the README, Steps 1 and 4.")
        sys.exit(1)

    try:
        print("\nCreating ticket in HubSpot...")
        ticket = create_ticket(token, payload)
        print(f"Created ticket {ticket.get('id')}.")
        print("Run 'python pull_tickets.py' to pull it back down.")
    except HubSpotError as error:
        print(f"\n{error}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
