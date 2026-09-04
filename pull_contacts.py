"""Pull contacts and their associated companies from HubSpot.

This file reads top-to-bottom in plain sections. Start with main() at the
bottom to see the overall flow, then read the helpers above it.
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
MAX_CONTACTS = 100  # Default cap so the first run is fast. Set MAX_CONTACTS in .env to change it.
SUMMARY_PREVIEW = 10  # How many contacts to list on screen. The files hold everyone.

# The columns we write to contacts.csv, in order.
FIELDNAMES = [
    "contact_id",
    "first_name",
    "last_name",
    "email",
    "phone",
    "company_count",
    "company_names",
    "primary_company_domain",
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

    Translates the common failures into plain-English HubSpotError messages
    and retries automatically when HubSpot asks us to slow down (HTTP 429),
    waiting a little longer each time so a busy moment doesn't kill a long pull.
    """
    for attempt in range(max_retries):
        try:
            response = requests.request(
                method, url, headers=_headers(token), params=params, json=json, timeout=30
            )
        except requests.RequestException as error:
            raise HubSpotError(f"Could not reach HubSpot: {error}") from error

        if response.status_code == 429:
            # HubSpot may say how long to wait (Retry-After, in seconds). If it
            # doesn't, wait 1s, then 2s, 4s, 8s... before trying again. Skip the
            # wait entirely after the last attempt — there's nothing left to retry.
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
                "'crm.objects.contacts.read' and 'crm.objects.companies.read', "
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


def list_contacts(token, max_contacts=MAX_CONTACTS):
    """Return up to `max_contacts` contacts, paging through HubSpot as needed.

    Asking for `associations=companies` makes HubSpot include each contact's
    linked company IDs in the same response, so there is no need for a
    separate call per contact.
    """
    contacts = []
    after = None

    while len(contacts) < max_contacts:
        params = {
            "limit": min(100, max_contacts - len(contacts)),
            "properties": "firstname,lastname,email,phone",
            "associations": "companies",
        }
        if after:
            params["after"] = after

        data = _request(
            "GET", f"{HUBSPOT_API_BASE}/crm/v3/objects/contacts", token, params=params
        )
        contacts.extend(data.get("results", []))

        after = data.get("paging", {}).get("next", {}).get("after")
        if not after:
            break

    return contacts[:max_contacts]


def batch_read_companies(token, company_ids):
    """Fetch many companies at once. Returns {company_id: company_record}."""
    companies_by_id = {}
    unique_ids = sorted(set(company_ids))

    for start in range(0, len(unique_ids), 100):
        batch = unique_ids[start:start + 100]
        data = _request(
            "POST",
            f"{HUBSPOT_API_BASE}/crm/v3/objects/companies/batch/read",
            token,
            json={"properties": ["name", "domain"], "inputs": [{"id": cid} for cid in batch]},
        )
        for company in data.get("results", []):
            if company.get("id") is not None:
                companies_by_id[str(company["id"])] = company

    return companies_by_id


# --- Turning raw HubSpot data into clean rows -------------------------------

def company_ids_from_contact(contact):
    """Pull the linked company IDs out of one raw HubSpot contact.

    HubSpot lists the same company more than once when it carries more than
    one label (e.g. "primary" and plain), so we keep each ID once, in the
    order HubSpot gave them. Like map_contact, this does no network calls.
    """
    companies = (contact.get("associations") or {}).get("companies") or {}
    company_ids = []
    for result in companies.get("results", []):
        company_id = result.get("id")
        if company_id is not None and str(company_id) not in company_ids:
            company_ids.append(str(company_id))
    return company_ids


def map_contact(contact, companies_by_id):
    """Turn one raw HubSpot contact (plus its companies) into a flat row.

    This is a "pure" function: it does no network calls, so it is easy to
    test. `contact["company_ids"]` is the list of company IDs we attached
    earlier; `companies_by_id` maps a company ID to its full record.
    """
    props = contact.get("properties") or {}
    company_ids = contact.get("company_ids") or []

    names = []
    for company_id in company_ids:
        company = companies_by_id.get(company_id, {})
        name = (company.get("properties", {}).get("name") or "").strip()
        if name:
            names.append(name)

    # By design we report only the FIRST linked company's domain. If that
    # company has no domain, this stays blank — we don't fall through to others.
    primary_company_domain = ""
    if company_ids:
        first_company = companies_by_id.get(company_ids[0], {})
        primary_company_domain = (first_company.get("properties", {}).get("domain") or "").strip()

    return {
        "contact_id": str(contact.get("id") or ""),
        "first_name": (props.get("firstname") or "").strip(),
        "last_name": (props.get("lastname") or "").strip(),
        "email": (props.get("email") or "").strip(),
        "phone": (props.get("phone") or "").strip(),
        "company_count": len(company_ids),
        "company_names": "; ".join(names),
        "primary_company_domain": primary_company_domain,
    }


# --- Showing and saving the results -----------------------------------------

def write_csv(rows, path="contacts.csv"):
    """Write the mapped rows to a CSV file.

    "utf-8-sig" adds a tiny invisible marker at the start of the file so Excel
    on Windows knows it is UTF-8 and shows accented names (José) correctly.
    Google Sheets and Python read it fine either way.
    """
    with open(path, "w", newline="", encoding="utf-8-sig") as handle:
        writer = csv.DictWriter(handle, fieldnames=FIELDNAMES)
        writer.writeheader()
        writer.writerows(rows)


# --- Saving to a database ---------------------------------------------------

def _sqlite_column_type(field):
    """The SQLite column declaration for one database column."""
    if field == "contact_id":
        return "TEXT PRIMARY KEY"
    if field == "company_count":
        return "INTEGER"
    return "TEXT"


def _add_column_if_missing(connection, column, column_type):
    """Add a column to the contacts table when an older contacts.db lacks it.

    Databases created before `last_pulled_at` existed keep every row; they
    just gain the new column (empty for contacts not seen since).
    """
    existing = [info[1] for info in connection.execute("PRAGMA table_info(contacts)")]
    if column not in existing:
        connection.execute(f"ALTER TABLE contacts ADD COLUMN {column} {column_type}")


def write_sqlite(rows, path="contacts.db", pulled_at=None):
    """Upsert the mapped rows into a local SQLite database.

    Creates contacts.db (and a `contacts` table whose columns come from
    FIELDNAMES plus `last_pulled_at`) if they don't exist yet, then inserts
    each row — updating any contact we've seen before, matched on contact_id.
    Nothing is ever dropped, so the database accumulates everyone you have ever
    pulled. Compare this with contacts.csv, which is a fresh snapshot of only
    the latest run.

    Every row also gets a `last_pulled_at` timestamp (UTC). That lets you spot
    contacts that stopped appearing in HubSpot without deleting anything.

    Returns the total number of contacts now stored in the database.
    """
    if pulled_at is None:
        pulled_at = datetime.now(timezone.utc).isoformat(timespec="seconds")

    all_fields = FIELDNAMES + ["last_pulled_at"]
    columns_sql = ", ".join(
        f"{field} {_sqlite_column_type(field)}" for field in all_fields
    )
    placeholders = ", ".join("?" for _ in all_fields)
    updates_sql = ", ".join(
        f"{field}=excluded.{field}" for field in all_fields if field != "contact_id"
    )
    insert_sql = (
        f"INSERT INTO contacts ({', '.join(all_fields)}) VALUES ({placeholders}) "
        f"ON CONFLICT(contact_id) DO UPDATE SET {updates_sql}"
    )

    connection = sqlite3.connect(path)
    try:
        connection.execute(f"CREATE TABLE IF NOT EXISTS contacts ({columns_sql})")
        _add_column_if_missing(connection, "last_pulled_at", "TEXT")
        connection.executemany(
            insert_sql,
            [[row[field] for field in FIELDNAMES] + [pulled_at] for row in rows],
        )
        connection.commit()
        total = connection.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
    finally:
        connection.close()
    return total


def print_summary(rows, csv_path="contacts.csv", db_path="contacts.db", db_total=None):
    """Print a short, readable summary to the screen."""
    print(f"\nPulled {len(rows)} contact(s) from HubSpot:\n")
    for row in rows[:SUMMARY_PREVIEW]:
        name = f"{row['first_name']} {row['last_name']}".strip() or "(no name)"
        email = row["email"] or "(no email)"
        companies = row["company_names"] or "(no companies)"
        print(f"  - {name}  |  {email}  |  companies: {companies}")
    hidden = len(rows) - SUMMARY_PREVIEW
    if hidden > 0:
        print(f"  ...and {hidden} more (open {csv_path} to see everyone).")
    print(f"\nSaved {len(rows)} row(s) to {csv_path}.")
    if db_total is None:
        print(f"Upserted {len(rows)} row(s) into {db_path}.\n")
    else:
        print(
            f"{db_path} now holds {db_total} contact(s) total "
            f"({len(rows)} pulled this run).\n"
        )


# --- Configuration ----------------------------------------------------------

def load_token():
    """Load the HubSpot token from a local .env file (or the environment)."""
    load_dotenv()
    return os.environ.get("HUBSPOT_TOKEN", "").strip()


def load_max_contacts():
    """Read an optional MAX_CONTACTS from .env (or the environment).

    Falls back to the default near the top of this file when it isn't set.
    """
    load_dotenv()
    value = os.environ.get("MAX_CONTACTS", "").strip()
    if not value:
        return MAX_CONTACTS
    if not value.isdigit() or int(value) < 1:
        raise HubSpotError(
            f"MAX_CONTACTS in .env must be a whole number of 1 or more (found '{value}')."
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
        max_contacts = load_max_contacts()
        print(f"Fetching up to {max_contacts} contacts from HubSpot...")
        contacts = list_contacts(token, max_contacts)
        print(f"Found {len(contacts)} contact(s). Fetching their companies...")

        all_company_ids = []
        for contact in contacts:
            contact["company_ids"] = company_ids_from_contact(contact)
            all_company_ids.extend(contact["company_ids"])

        companies_by_id = batch_read_companies(token, all_company_ids) if all_company_ids else {}

        rows = [map_contact(contact, companies_by_id) for contact in contacts]
        write_csv(rows)
        db_total = write_sqlite(rows)
        print_summary(rows, db_total=db_total)
    except HubSpotError as error:
        print(f"\n{error}\n")
        sys.exit(1)


if __name__ == "__main__":
    main()
