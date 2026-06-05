"""Pull contacts and their associated companies from HubSpot.

This file reads top-to-bottom in plain sections. Start with main() at the
bottom to see the overall flow, then read the helpers above it.
"""

import csv
import os
import sys
import time

import requests
from dotenv import load_dotenv

# Where HubSpot lives, and a friendly default cap so the first run is fast.
HUBSPOT_API_BASE = "https://api.hubapi.com"
MAX_CONTACTS = 100  # Raise or remove this to pull more (see README).

# The columns we write to contacts.csv, in order.
FIELDNAMES = [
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


def _request(method, url, token, *, params=None, json=None, max_retries=3):
    """Make one HubSpot API call and return the parsed JSON.

    Translates the common failures into plain-English HubSpotError messages
    and retries automatically when HubSpot asks us to slow down (HTTP 429).
    """
    for _ in range(max_retries):
        try:
            response = requests.request(
                method, url, headers=_headers(token), params=params, json=json, timeout=30
            )
        except requests.RequestException as error:
            raise HubSpotError(f"Could not reach HubSpot: {error}") from error

        if response.status_code == 429:
            # Retry-After is usually a number of seconds, but can be missing,
            # empty, or even a date. Fall back to a safe 1-second wait.
            try:
                wait_seconds = max(int(response.headers.get("Retry-After", "1") or "1"), 1)
            except ValueError:
                wait_seconds = 1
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
    """Return up to `max_contacts` contacts, paging through HubSpot as needed."""
    contacts = []
    after = None

    while len(contacts) < max_contacts:
        params = {
            "limit": min(100, max_contacts - len(contacts)),
            "properties": "firstname,lastname,email,phone",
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


def get_company_ids_for_contact(token, contact_id):
    """Return the IDs of companies associated with one contact.

    Note: this makes one API call per contact. For much larger pulls you
    could switch to HubSpot's batch-associations endpoint instead.
    """
    url = f"{HUBSPOT_API_BASE}/crm/v4/objects/contacts/{contact_id}/associations/companies"
    data = _request("GET", url, token)
    return [
        str(result["toObjectId"])
        for result in data.get("results", [])
        if result.get("toObjectId") is not None
    ]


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
        "first_name": (props.get("firstname") or "").strip(),
        "last_name": (props.get("lastname") or "").strip(),
        "email": (props.get("email") or "").strip(),
        "phone": (props.get("phone") or "").strip(),
        "company_count": len(company_ids),
        "company_names": "; ".join(names),
        "primary_company_domain": primary_company_domain,
    }
