"""Pull tickets and their associated contact from HubSpot.

Sibling to pull_contacts.py — same shape, different HubSpot object. This file
reads top-to-bottom in plain sections. Start with main() at the bottom to see
the overall flow, then read the helpers above it.
"""

import csv
from datetime import datetime, timezone
import os
import sqlite3
import sys
import time

import requests
from dotenv import load_dotenv

# Where HubSpot lives, and a friendly default cap so the first run is fast.
HUBSPOT_API_BASE = "https://api.hubapi.com"
MAX_TICKETS = 100  # Default cap so the first run is fast. Set MAX_TICKETS in .env to change it.
SUMMARY_PREVIEW = 10  # How many tickets to list on screen. The files hold everyone.

# The columns we write to tickets.csv, in order.
#
# NOTE on pipeline / pipeline_stage: HubSpot stores these as internal IDs
# (e.g. "0", "1"), not the human-readable names you see in the HubSpot UI.
# Looking up the friendly names needs a separate call to the pipelines API
# (GET /crm/v3/pipelines/tickets) — left out here to keep this first version
# small. Ask your AI assistant to add that lookup if you want readable names.
FIELDNAMES = [
    "ticket_id",
    "subject",
    "pipeline",
    "pipeline_stage",
    "priority",
    "contact_id",
    "contact_name",
    "contact_email",
]


# --- Talking to HubSpot -----------------------------------------------------

class HubSpotError(Exception):
    """A problem we can explain to a human (bad token, missing scope, etc.)."""


def _headers(token):
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
    }


def _request(method, url, token, *, params=None, json=None, max_retries=5):
    """Make one HubSpot API call and return the parsed JSON.

    Same retry/error handling as pull_contacts.py's _request — see that file
    for the reasoning. Duplicated here (rather than imported) so this script
    stays a single, self-contained file, same as pull_contacts.py.
    """
    for attempt in range(max_retries):
        try:
            response = requests.request(
                method, url, headers=_headers(token), params=params, json=json, timeout=30
            )
        except requests.RequestException as error:
            raise HubSpotError(f"Could not reach HubSpot: {error}") from error

        if response.status_code == 429:
            if attempt < max_retries - 1:
                try:
                    wait_seconds = max(int(response.headers.get("Retry-After", "")), 1)
                except ValueError:
                    wait_seconds = 2 ** attempt
                time.sleep(wait_seconds)
            continue

        if response.status_code == 401:
            raise HubSpotError(
                "HubSpot rejected your token (401). Recreate your Private App "
                "token and update .env — see README, Step 1."
            )

        if response.status_code == 403:
            raise HubSpotError(
                "Your Private App is missing a scope (403). Add "
                "'crm.objects.tickets.read' and 'crm.objects.contacts.read', "
                "then run it again."
            )

        if not response.ok:
            raise HubSpotError(
                f"HubSpot returned an error ({response.status_code}): {response.text[:200]}"
            )

        return response.json()

    raise HubSpotError(
        "HubSpot is rate-limiting this script (429). Wait a minute and try again."
    )


def list_tickets(token, max_tickets=MAX_TICKETS):
    """Return up to `max_tickets` tickets, paging through HubSpot as needed.

    Asking for `associations=contacts` makes HubSpot include each ticket's
    linked contact IDs in the same response, so there is no need for a
    separate call per ticket.
    """
    tickets = []
    after = None

    while len(tickets) < max_tickets:
        params = {
            "limit": min(100, max_tickets - len(tickets)),
            "properties": "subject,hs_pipeline,hs_pipeline_stage,hs_ticket_priority",
            "associations": "contacts",
        }
        if after:
            params["after"] = after

        data = _request(
            "GET", f"{HUBSPOT_API_BASE}/crm/v3/objects/tickets", token, params=params
        )
        tickets.extend(data.get("results", []))

        after = data.get("paging", {}).get("next", {}).get("after")
        if not after:
            break

    return tickets[:max_tickets]


def batch_read_contacts(token, contact_ids):
    """Fetch many contacts at once. Returns {contact_id: contact_record}."""
    contacts_by_id = {}
    unique_ids = sorted(set(contact_ids))

    for start in range(0, len(unique_ids), 100):
        batch = unique_ids[start:start + 100]
        data = _request(
            "POST",
            f"{HUBSPOT_API_BASE}/crm/v3/objects/contacts/batch/read",
            token,
            json={
                "properties": ["firstname", "lastname", "email"],
                "inputs": [{"id": cid} for cid in batch],
            },
        )
        for contact in data.get("results", []):
            if contact.get("id") is not None:
                contacts_by_id[str(contact["id"])] = contact

    return contacts_by_id


# --- Turning raw HubSpot data into clean rows -------------------------------

def contact_ids_from_ticket(ticket):
    """Pull the linked contact IDs out of one raw HubSpot ticket.

    Mirrors company_ids_from_contact in pull_contacts.py: dedupes and keeps
    HubSpot's order. Does no network calls.
    """
    contacts = (ticket.get("associations") or {}).get("contacts") or {}
    contact_ids = []
    for result in contacts.get("results", []):
        contact_id = result.get("id")
        if contact_id is not None and str(contact_id) not in contact_ids:
            contact_ids.append(str(contact_id))
    return contact_ids


def map_ticket(ticket, contacts_by_id):
    """Turn one raw HubSpot ticket (plus its contact) into a flat row.

    This is a "pure" function: it does no network calls, so it is easy to
    test. `ticket["contact_ids"]` is the list of contact IDs we attached
    earlier; `contacts_by_id` maps a contact ID to its full record.

    By design we report only the FIRST associated contact, same as
    pull_contacts.py reports only the first linked company — most tickets
    only have one, and this keeps the CSV to one row per ticket.
    """
    props = ticket.get("properties") or {}
    contact_ids = ticket.get("contact_ids") or []

    contact_id = contact_ids[0] if contact_ids else ""
    contact_name = ""
    contact_email = ""
    if contact_id:
        contact = contacts_by_id.get(contact_id, {})
        cprops = contact.get("properties", {})
        first = (cprops.get("firstname") or "").strip()
        last = (cprops.get("lastname") or "").strip()
        contact_name = f"{first} {last}".strip()
        contact_email = (cprops.get("email") or "").strip()

    return {
        "ticket_id": str(ticket.get("id") or ""),
        "subject": (props.get("subject") or "").strip(),
        "pipeline": (props.get("hs_pipeline") or "").strip(),
        "pipeline_stage": (props.get("hs_pipeline_stage") or "").strip(),
        "priority": (props.get("hs_ticket_priority") or "").strip(),
        "contact_id": contact_id,
        "contact_name": contact_name,
        "contact_email": contact_email,
    }


# --- Showing and saving the results -----------------------------------------

def write_csv(rows, path="tickets.csv"):
    """Write the mapped rows to a CSV file.

    Same "utf-8-sig" trick as pull_contacts.py's write_csv (so Excel on
    Windows shows accented names correctly) — see that file for why.
    """
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


# --- Saving to a database ---------------------------------------------------

def _sqlite_column_type(field):
    """The SQLite column declaration for one database column."""
    if field == "ticket_id":
        return "TEXT PRIMARY KEY"
    return "TEXT"


def _add_column_if_missing(connection, column, column_type):
    existing = [info[1] for info in connection.execute("PRAGMA table_info(tickets)")]
    if column not in existing:
        connection.execute(f"ALTER TABLE tickets ADD COLUMN {column} {column_type}")


def write_sqlite(rows, path="tickets.db", pulled_at=None):
    """Upsert the mapped rows into a local SQLite database.

    Same accumulate-forever design as pull_contacts.py's write_sqlite:
    matched on ticket_id, nothing is ever dropped, and every row gets a
    last_pulled_at (UTC) timestamp. Returns the total number of tickets now
    stored in the database.
    """
    if pulled_at is None:
        pulled_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    all_fields = FIELDNAMES + ["last_pulled_at"]
    columns_sql = ", ".join(
        f"{field} {_sqlite_column_type(field)}" for field in all_fields
    )
    placeholders = ", ".join("?" for _ in all_fields)
    updates_sql = ", ".join(
        f"{field}=excluded.{field}" for field in all_fields if field != "ticket_id"
    )
    insert_sql = (
        f"INSERT INTO tickets ({', '.join(all_fields)}) VALUES ({placeholders}) "
        f"ON CONFLICT(ticket_id) DO UPDATE SET {updates_sql}"
    )

    connection = sqlite3.connect(path)
    try:
        connection.execute(f"CREATE TABLE IF NOT EXISTS tickets ({columns_sql})")
        _add_column_if_missing(connection, "last_pulled_at", "TEXT")
        connection.executemany(
            insert_sql,
            [[row[field] for field in FIELDNAMES] + [pulled_at] for row in rows],
        )
        connection.commit()
        total = connection.execute("SELECT COUNT(*) FROM tickets").fetchone()[0]
    finally:
        connection.close()
    return total


def print_summary(rows, csv_path="tickets.csv", db_path="tickets.db", db_total=None):
    """Print a short, readable summary to the screen."""
    print(f"\nPulled {len(rows)} ticket(s) from HubSpot:\n")
    for row in rows[:SUMMARY_PREVIEW]:
        subject = row["subject"] or "(no subject)"
        priority = row["priority"] or "(no priority)"
        contact = row["contact_name"] or "(no contact)"
        print(f"  - {subject}  |  priority: {priority}  |  contact: {contact}")
    hidden = len(rows) - SUMMARY_PREVIEW
    if hidden > 0:
        print(f"  ...and {hidden} more (open {csv_path} to see everyone).")
    print(f"\nSaved {len(rows)} row(s) to {csv_path}.")
    if db_total is None:
        print(f"Upserted {len(rows)} row(s) into {db_path}.\n")
    else:
        print(
            f"{db_path} now holds {db_total} ticket(s) total "
            f"({len(rows)} pulled this run).\n"
        )


# --- Configuration ----------------------------------------------------------

def load_token():
    """Load the HubSpot token from a local .env file (or the environment)."""
    load_dotenv()
    return os.environ.get("HUBSPOT_TOKEN", "").strip()


def load_max_tickets():
    """Read an optional MAX_TICKETS from .env (or the environment).

    Falls back to the default near the top of this file when it isn't set.
    """
    load_dotenv()
    value = os.environ.get("MAX_TICKETS", "").strip()
    if not value:
        return MAX_TICKETS
    if not value.isdigit() or int(value) < 1:
        raise HubSpotError(
            f"MAX_TICKETS in .env must be a whole number of 1 or more (found '{value}')."
        )
    return int(value)


# --- The overall flow -------------------------------------------------------

def main():
    token = load_token()
    if not token or token == "paste-your-private-app-token-here":
        print("No HUBSPOT_TOKEN found.")
        print("Copy .env.example to .env and paste your Private App token.")
        print("See the README, Steps 1 and 4.")
        sys.exit(1)

    try:
        max_tickets = load_max_tickets()
        print(f"Fetching up to {max_tickets} tickets from HubSpot...")
        tickets = list_tickets(token, max_tickets)
        print(f"Found {len(tickets)} ticket(s). Fetching their contacts...")

        all_contact_ids = []
        for ticket in tickets:
            ticket["contact_ids"] = contact_ids_from_ticket(ticket)
            all_contact_ids.extend(ticket["contact_ids"])

        contacts_by_id = batch_read_contacts(token, all_contact_ids) if all_contact_ids else {}

        rows = [map_ticket(ticket, contacts_by_id) for ticket in tickets]
        write_csv(rows)
        db_total = write_sqlite(rows)
        print_summary(rows, db_total=db_total)
    except HubSpotError as error:
        print(f"\n{error}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
