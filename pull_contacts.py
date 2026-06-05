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
