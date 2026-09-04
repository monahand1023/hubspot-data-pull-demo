"""Show a few example insights from the contacts.db that pull_contacts.py builds.

Run `python pull_contacts.py` first to create and fill contacts.db, then run
`python report.py` to see simple summaries. This is a starting point — edit the
queries in build_report() or ask your AI assistant to add your own.

It only reads the local database. It makes no network calls and changes nothing.
"""

import os
import sqlite3
import sys


def build_report(path="contacts.db"):
    """Return a few summary numbers computed from contacts.db.

    Returns a plain dict so it's easy to test and easy to print.
    """
    connection = sqlite3.connect(path)
    try:
        connection.row_factory = sqlite3.Row
        total = connection.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
        with_company = connection.execute(
            "SELECT COUNT(*) FROM contacts WHERE company_count > 0"
        ).fetchone()[0]
        top_domains = [
            (row["primary_company_domain"], row["n"])
            for row in connection.execute(
                "SELECT primary_company_domain, COUNT(*) AS n FROM contacts "
                "WHERE primary_company_domain != '' "
                "GROUP BY primary_company_domain "
                "ORDER BY n DESC, primary_company_domain LIMIT 5"
            ).fetchall()
        ]
        most_connected = [
            (
                f"{row['first_name']} {row['last_name']}".strip() or "(no name)",
                row["company_count"],
            )
            for row in connection.execute(
                "SELECT first_name, last_name, company_count FROM contacts "
                "WHERE company_count > 0 "
                "ORDER BY company_count DESC, contact_id LIMIT 5"
            ).fetchall()
        ]
        last_pull = connection.execute(
            "SELECT MAX(last_pulled_at) FROM contacts"
        ).fetchone()[0]
        missing_from_last_pull = 0
        if last_pull:
            missing_from_last_pull = connection.execute(
                "SELECT COUNT(*) FROM contacts "
                "WHERE last_pulled_at IS NULL OR last_pulled_at < ?",
                (last_pull,),
            ).fetchone()[0]
    finally:
        connection.close()

    return {
        "total_contacts": total,
        "contacts_with_a_company": with_company,
        "top_company_domains": top_domains,
        "most_connected_contacts": most_connected,
        "last_pull_at": last_pull,
        "missing_from_last_pull": missing_from_last_pull,
    }


def print_report(report):
    """Print a report dict (from build_report) in a friendly way."""
    print(f"\nContacts in the database: {report['total_contacts']}")
    print(f"  ...with at least one company: {report['contacts_with_a_company']}")
    if report["last_pull_at"]:
        print(f"  ...last pulled at: {report['last_pull_at']}")
        print(f"  ...not touched by the latest pull: {report['missing_from_last_pull']}")
        print("     (this includes anyone outside your current MAX_CONTACTS limit, and any")
        print("     older rows pulled before this column existed — not necessarily people")
        print("     who left HubSpot)")

    print("\nTop company domains:")
    if report["top_company_domains"]:
        for domain, count in report["top_company_domains"]:
            print(f"  - {domain}  ({count})")
    else:
        print("  (none yet)")

    print("\nMost-connected contacts:")
    if report["most_connected_contacts"]:
        for name, count in report["most_connected_contacts"]:
            label = "company" if count == 1 else "companies"
            print(f"  - {name}  ({count} {label})")
    else:
        print("  (none yet)")
    print()


def main(path="contacts.db"):
    if not os.path.exists(path):
        print(f"No {path} found. Run 'python pull_contacts.py' first to create it.")
        sys.exit(1)
    try:
        report = build_report(path)
    except sqlite3.OperationalError:
        print(f"{path} isn't ready yet. Run 'python pull_contacts.py' first; it creates (and upgrades) the database.")
        sys.exit(1)
    print_report(report)


if __name__ == "__main__":
    main()
