from pull_contacts import company_ids_from_contact, map_contact


def test_maps_contact_with_two_companies():
    contact = {
        "id": "1",
        "properties": {
            "firstname": "Ada",
            "lastname": "Lovelace",
            "email": "ada@example.com",
            "phone": "+1 555 0100",
        },
        "company_ids": ["101", "102"],
    }
    companies_by_id = {
        "101": {"id": "101", "properties": {"name": "Analytical Engines", "domain": "analytical.example"}},
        "102": {"id": "102", "properties": {"name": "Difference Co", "domain": "difference.example"}},
    }

    row = map_contact(contact, companies_by_id)

    assert row == {
        "contact_id": "1",
        "first_name": "Ada",
        "last_name": "Lovelace",
        "email": "ada@example.com",
        "phone": "+1 555 0100",
        "company_count": 2,
        "company_names": "Analytical Engines; Difference Co",
        "primary_company_domain": "analytical.example",
    }


def test_contact_with_no_companies():
    contact = {
        "id": "2",
        "properties": {
            "firstname": "Grace",
            "lastname": "Hopper",
            "email": "grace@example.com",
            "phone": "",
        },
        "company_ids": [],
    }

    row = map_contact(contact, {})

    assert row["company_count"] == 0
    assert row["company_names"] == ""
    assert row["primary_company_domain"] == ""


def test_handles_missing_fields_gracefully():
    contact = {"id": "3", "properties": {}}  # no names, no company_ids key

    row = map_contact(contact, {})

    assert row["first_name"] == ""
    assert row["last_name"] == ""
    assert row["email"] == ""
    assert row["phone"] == ""
    assert row["company_count"] == 0
    assert row["company_names"] == ""
    assert row["primary_company_domain"] == ""


def test_contact_id_defaults_to_empty_when_id_missing():
    row = map_contact({"properties": {}}, {})  # no "id" key at all
    assert row["contact_id"] == ""


def test_company_id_not_in_companies_by_id_is_skipped():
    contact = {
        "id": "4",
        "properties": {"firstname": "Alan", "lastname": "Turing", "email": "alan@example.com", "phone": ""},
        "company_ids": ["201", "202"],  # 201 is missing from companies_by_id
    }
    companies_by_id = {
        "202": {"id": "202", "properties": {"name": "Bombe Ltd", "domain": "bombe.example"}},
    }

    row = map_contact(contact, companies_by_id)

    assert row["company_count"] == 2  # counts linked ids, even the missing one
    assert row["company_names"] == "Bombe Ltd"  # the missing company contributes no name
    assert row["primary_company_domain"] == ""  # first id (201) is missing -> no domain


def test_company_ids_from_contact_dedupes_and_keeps_order():
    contact = {
        "id": "1",
        "associations": {
            "companies": {
                "results": [
                    {"id": "101", "type": "contact_to_company"},
                    {"id": "101", "type": "contact_to_company_unlabeled"},  # same company, second label
                    {"id": 102, "type": "contact_to_company_unlabeled"},    # numeric id -> string
                ]
            }
        },
    }
    assert company_ids_from_contact(contact) == ["101", "102"]


def test_company_ids_from_contact_with_no_associations():
    assert company_ids_from_contact({"id": "2"}) == []
    assert company_ids_from_contact({"id": "3", "associations": {}}) == []
    assert company_ids_from_contact({"id": "4", "associations": None}) == []
    assert company_ids_from_contact(
        {"id": "5", "associations": {"companies": {"results": [{"type": "x"}]}}}
    ) == []
