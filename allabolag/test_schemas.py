"""Offline tests for the /allabolag/* request schemas: the forms each
param accepts, what is refused, and the message a caller reads.

    python -m pytest allabolag/test_schemas.py -q
"""
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from allabolag import schemas  # noqa: E402
from schema_fields import load_query  # noqa: E402


def ok(schema, **query):
    data, errors = load_query(schema, query)
    assert errors is None, errors
    return data


def refused(schema, field, **query):
    data, errors = load_query(schema, query)
    assert data is None and field in errors["errors"], errors
    return errors["errors"][field][0]


# ---- company / person ----------------------------------------------------------------

@pytest.mark.parametrize("given, expected", [
    ("556251-4272", "5562514272"),
    ("5562514272", "5562514272"),
    ("2jzrzhci5yh9f", "2JZRZHCI5YH9F"),
    ("https://www.allabolag.se/foretag/grinda-w%C3%A4rdshus-ab/vaxholm/restauranger/2JZRZHCI5YH9F", "2JZRZHCI5YH9F"),
    ("https://www.allabolag.se/bokslut/x/y/z/2JZRZHCI5YH9F", "2JZRZHCI5YH9F"),
    ("https://www.allabolag.se/5562514272", "5562514272"),
    ("82102215784110", "82102215784110"),
])
def test_company_takes_a_number_an_id_or_a_link(given, expected):
    assert ok(schemas.CompanySchema, company=given) == {"company": expected}


def test_company_refusals():
    assert "organisation number" in refused(schemas.CompanySchema, "company", company="abc")
    assert refused(schemas.CompanySchema, "company", company="https://example.com/foretag/a/b/c/2JZRZHCI5YH9F") == "Must be an allabolag.se link."
    assert "company link" in refused(schemas.CompanySchema, "company", company="https://www.allabolag.se/branscher")
    assert refused(schemas.CompanySchema, "company") == "Missing data for required field."
    assert refused(schemas.CompanySchema, "company", company=" ") == "Must not be empty."
    assert refused(schemas.CompanySchema, "id", company="5562514272", id="1") == "Unknown field."


def test_person_takes_an_id_or_a_link():
    assert ok(schemas.PersonSchema, person="10546585") == {"person": "10546585"}
    assert ok(schemas.PersonSchema, person="https://www.allabolag.se/befattning/jan-stefan-pfister/-/10546585") == {"person": "10546585"}
    assert "person id" in refused(schemas.PersonSchema, "person", person="abc")
    assert "person link" in refused(schemas.PersonSchema, "person", person="https://www.allabolag.se/foretag/a/b/c/2JZRZHCI5YH9F")


# ---- companies/search ----------------------------------------------------------------

def test_search_defaults_and_tokens():
    assert ok(schemas.CompaniesSearchSchema, query="  Restauranger ") == {
        "query": "Restauranger", "search_by": "auto", "status": "active", "sort": None,
        "county": None, "municipality": None, "city": None, "page": 1}
    data = ok(schemas.CompaniesSearchSchema, query="volvo", search_by="NAME", sort="Revenue_Desc", county="stockholm",
              municipality="solna", city="kista", page="3")
    assert (data["search_by"], data["sort"], data["city"], data["page"]) == ("name", "revenueDesc", "Kista", 3)
    assert (data["county"], data["municipality"]) == ("stockholm", "solna")       # api.py finds the site's spelling (or answers 404)
    assert ok(schemas.CompaniesSearchSchema, query="x", sort="relevance")["sort"] is None
    assert ok(schemas.CompaniesSearchSchema, query="x", sort="employees_asc")["sort"] == "numEmployeesAsc"
    assert ok(schemas.CompaniesSearchSchema, query="x", status="inactive", page="2")["status"] == "inactive"


def test_search_refusals():
    assert refused(schemas.CompaniesSearchSchema, "query") == "Missing data for required field."
    assert refused(schemas.CompaniesSearchSchema, "sort", query="x", sort="profit_desc") == \
        "Must be one of: relevance, revenue_desc, revenue_asc, employees_desc, employees_asc."
    assert refused(schemas.CompaniesSearchSchema, "search_by", query="x", search_by="people") == "Must be one of: auto, name."
    assert "400" in refused(schemas.CompaniesSearchSchema, "page", query="x", page="401")
    assert refused(schemas.CompaniesSearchSchema, "page", query="x", page="0")
    # the site's list of deregistered companies takes no sort and no place: say so instead of ignoring them
    for name, value in (("sort", "revenue_desc"), ("county", "Stockholm"), ("municipality", "Solna"), ("city", "Kista")):
        assert "takes no sort and no place filter" in refused(schemas.CompaniesSearchSchema, name, query="x", status="inactive", **{name: value})
    assert "leave search_by out" in refused(schemas.CompaniesSearchSchema, "search_by", query="x", status="inactive", search_by="name")


def test_suggestions_need_two_characters():
    assert ok(schemas.CompaniesSuggestionsSchema, query="sp") == {"query": "sp"}
    assert refused(schemas.CompaniesSuggestionsSchema, "query", query="s") == "Must be at least 2 characters."


# ---- companies/list ------------------------------------------------------------------

def test_list_with_nothing_set():
    data = ok(schemas.CompaniesListSchema)
    assert data.pop("page") == 1 and set(data.values()) == {None}
    assert set(data) == {"industry", "sni_code", "location", "postcode", "company_type", "revenue_min", "revenue_max",
                         "profit_min", "profit_max", "employees_min", "employees_max", "has_phone", "has_email",
                         "has_address", "sort"}


def test_list_values_are_put_in_the_form_the_site_takes():
    data = ok(schemas.CompaniesListSchema, industry=" Restauranger ", sni_code="55101, 56.110", location="solna, uppsala",
              postcode="11120", company_type="LIMITED_COMPANY", revenue_min="1000000", profit_min="-5000", employees_max="50",
              has_phone="true", has_email="1", sort="registration_date_desc", page="1000")
    assert (data["industry"], data["sni_code"], data["location"], data["postcode"]) == ("Restauranger", "55.101,56.110", "solna, uppsala", "111 20")
    assert (data["company_type"], data["revenue_min"], data["profit_min"], data["employees_max"]) == ("AB", 1000000, -5000, 50)
    assert (data["has_phone"], data["has_email"], data["has_address"]) == (True, True, None)
    assert (data["sort"], data["page"]) == ("registrationDateDesc", 1000)


@pytest.mark.parametrize("given, token", [
    ("sole_trader", "EF"), ("partnership", "HB/KB"), ("other", "OVR"),
    ("bostadsrättsförening", "Bostadsrättsförening"), ("Kommanditbolag", "Kommanditbolag"),
])
def test_list_company_types(given, token):
    assert ok(schemas.CompaniesListSchema, company_type=given)["company_type"] == token


@pytest.mark.parametrize("sort, token", [
    ("relevance", None), ("name_asc", "companyNameAsc"), ("industry", "naceIndustryName"), ("postcode", "postNumber"),
    ("revenue_desc", "revenueDesc"), ("revenue_asc", "revenueAsc"), ("profit_desc", "profitDesc"), ("profit_asc", "profitAsc"),
    ("employees_desc", "numEmployeesDesc"), ("employees_asc", "numEmployeesAsc"),
    ("registration_date_desc", "registrationDateDesc"), ("registration_date_asc", "registrationDateAsc"),
])
def test_list_sorts(sort, token):
    assert ok(schemas.CompaniesListSchema, sort=sort)["sort"] == token


def test_list_refusals():
    assert refused(schemas.CompaniesListSchema, "sort", sort="bogus").startswith("Must be one of: relevance, name_asc")
    assert refused(schemas.CompaniesListSchema, "postcode", postcode="abc") == "Must be a Swedish postcode: five digits (111 20 or 11120)."
    assert "SNI code of 2 to 5 digits" in refused(schemas.CompaniesListSchema, "sni_code", sni_code="abc")
    assert "limited_company" in refused(schemas.CompaniesListSchema, "company_type", company_type="gmbh")
    assert refused(schemas.CompaniesListSchema, "has_phone", has_phone="false") == "Must be true, or not provided."
    assert refused(schemas.CompaniesListSchema, "revenue_max", revenue_min="10", revenue_max="5") == "Must not be below revenue_min."
    assert refused(schemas.CompaniesListSchema, "employees_max", employees_min="10", employees_max="5") == "Must not be below employees_min."
    assert refused(schemas.CompaniesListSchema, "employees_min", employees_min="-1")
    assert refused(schemas.CompaniesListSchema, "revenue_min", revenue_min="lots") == "Not a valid integer."
    assert "1000" in refused(schemas.CompaniesListSchema, "page", page="1001")
    assert refused(schemas.CompaniesListSchema, "country", country="se") == "Unknown field."


# ---- the register lists, people, reference lists -------------------------------------

def test_register_lists():
    assert ok(schemas.CompaniesRegisterSchema) == {"industry": None, "location": None, "page": 1}
    assert ok(schemas.CompaniesRegisterSchema, industry="10006755", location="Stockholm", page="2") == \
        {"industry": "10006755", "location": "Stockholm", "page": 2}
    assert refused(schemas.CompaniesRegisterSchema, "page", page="1001")
    assert refused(schemas.CompaniesRegisterSchema, "sort", sort="x") == "Unknown field."


def test_people_search():
    assert ok(schemas.PeopleSearchSchema, query="Anders Svensson") == {"query": "Anders Svensson", "page": 1}
    assert refused(schemas.PeopleSearchSchema, "page", query="x", page="401")
    assert refused(schemas.PeopleSearchSchema, "query", query="") == "Must not be empty."


def test_reference_lists():
    assert ok(schemas.IndustriesListSchema) == {"type": "industry"}
    assert ok(schemas.IndustriesListSchema, type="SNI") == {"type": "sni"}
    assert refused(schemas.IndustriesListSchema, "type", type="x") == "Must be one of: industry, sni."
    assert ok(schemas.LocationsListSchema) == {}
    assert refused(schemas.LocationsListSchema, "county", county="x") == "Unknown field."


def test_every_field_says_what_it_takes():
    for name in dir(schemas):
        schema = getattr(schemas, name)
        if isinstance(schema, type) and issubclass(schema, schemas.BaseSchema) and schema is not schemas.BaseSchema:
            for field_name, field in schema().fields.items():
                assert field.metadata.get("description"), f"{name}.{field_name} has no description"
