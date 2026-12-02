"""Offline tests for the /allabolag/* endpoint functions: what each answer
is cut from, which upstream call a set of params becomes, paging, and the
three values the config switches keep back.

    python -m pytest allabolag/test_api.py -q

No network and no cache: fetch.* is replaced per test (answering from the
fixtures and recording what it was asked) and cached_call just runs the
function.
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from allabolag import api, fetch  # noqa: E402

FX = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def fixture(name):
    path = os.path.join(FX, name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return json.loads(f.read())
    with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
        return json.loads(f.read())


def keys_everywhere(value, found=None):
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, item in value.items():
            found.add(key)
            keys_everywhere(item, found)
    elif isinstance(value, list):
        for item in value:
            keys_everywhere(item, found)
    return found


@pytest.fixture
def site(monkeypatch):
    """fetch.* answered from fixtures; `site.calls` records (function, argument)."""
    class State:
        pass
    state = State()
    state.calls = []
    state.company = "company_spotify_ab.json"
    state.search = "search_industry_restauranger.json"
    state.listing = "list_restaurants_stockholm_by_revenue.json"

    def record(name, answer):
        def call(*args):
            state.calls.append((name, args[0] if args else None))
            result = answer(*args)
            if isinstance(result, Exception):
                raise result
            return result
        monkeypatch.setattr(fetch, name, call)

    record("fetch_company", lambda company: fixture(state.company)["pageProps"])
    record("fetch_search", lambda params: fixture(state.search)["pageProps"])
    record("fetch_segmentation", lambda params: fixture(state.listing)["pageProps"])
    record("fetch_liquidations", lambda params: fixture("insolvencies.json")["pageProps"])
    record("fetch_establishments", lambda params: fixture("new_companies.json")["pageProps"])
    record("fetch_person", lambda person: fixture("person_many_roles.json"))
    record("fetch_group", lambda legal_id: fixture("group_spotify.json"))
    record("fetch_offices", lambda legal_id: fixture("offices_spotify.json"))
    record("fetch_events", lambda legal_id: fixture("events_grinda_wardshus.json"))
    record("fetch_suggestions", lambda query: fixture("suggestions_spotify.json"))
    record("fetch_industries", lambda: fixture("industries.json"))
    record("fetch_sni_codes", lambda: fixture("sni_codes.json"))
    record("fetch_locations", lambda: fixture("locations.json"))
    monkeypatch.setattr(api, "cached_call", lambda namespace, data, fn, ttl, **kw: fn(**data))
    for switch in ("ALLABOLAG_SHAREHOLDER_NAMES", "ALLABOLAG_BIRTH_DATES", "ALLABOLAG_UNLISTED_FIGURES"):
        monkeypatch.setattr(config, switch, False)
    state.asked = lambda name: [arg for called, arg in state.calls if called == name]
    return state


# ---- one company ---------------------------------------------------------------------

def test_details_is_the_record_without_the_parts_other_endpoints_carry(site):
    answer = api.company_details("5567037485")
    assert site.asked("fetch_company") == ["5567037485"]
    assert list(answer)[:5] == ["id", "org_number", "name", "legal_name", "link"]
    assert (answer["id"], answer["org_number"], answer["revenue"]) == ("2K2GXM5I5YH40", "556703-7485", 114518989000)
    assert not {"legal_id", "accounts", "group_accounts", "offices", "annual_report_periods"} & set(answer)
    assert (answer["offices_count"], answer["accounts_years"]) == (2, [2025, 2024, 2023, 2022, 2021])
    assert answer["roles"] and answer["trademarks"] and answer["related_companies"]
    # the contact block ends with contact_persons: website contacts go right after it (routes.py)
    keys = list(answer)
    assert keys.index("website") < keys.index("social") < keys.index("contact_persons") < keys.index("address")


def test_what_the_pages_do_not_show_is_kept_back_until_a_switch_says_otherwise(site, monkeypatch):
    site.company = "company_grinda_wardshus.json"
    answer = api.company_details("5562514272")
    assert answer["shareholders"] is None and answer["shareholders_count"] == 1
    assert "birth_date" not in keys_everywhere(answer) and answer["roles"][0]["birth_year"] == 1961
    assert "other_figures" not in keys_everywhere(api.company_financials("5562514272"))
    monkeypatch.setattr(config, "ALLABOLAG_SHAREHOLDER_NAMES", True)
    monkeypatch.setattr(config, "ALLABOLAG_BIRTH_DATES", True)
    monkeypatch.setattr(config, "ALLABOLAG_UNLISTED_FIGURES", True)
    answer = api.company_details("5562514272")
    assert answer["shareholders"] == [{"name": "Jan Stefan Pfister", "share_pct": None, "shares": 1, "id": None}]
    assert answer["roles"][0]["birth_date"] == "1961-07-28"
    assert api.company_financials("5562514272")["accounts"][0]["other_figures"]


def test_financials(site):
    answer = api.company_financials("5567037485")
    assert list(answer)[:4] == ["id", "org_number", "name", "link"]
    assert (answer["currency"], answer["accounts_count"], answer["group_accounts_count"]) == ("SEK", 5, 3)
    assert answer["accounts"][0]["income_statement"]["revenue"] == 114518989000
    assert answer["annual_report_periods"][0] == "2025-12" and answer["share_capital"] == 11000
    site.company = "company_inactive.json"
    empty = api.company_financials("9697176817")
    assert (empty["accounts"], empty["group_accounts"], empty["currency"]) == ([], [], None)


def test_network_asks_for_the_tree_by_organisation_number(site):
    answer = api.company_network("2K2GXM5I5YH40")
    assert site.asked("fetch_group") == ["5567037485"]              # never the company id
    assert (answer["companies_count"], answer["subsidiaries_count"], answer["parent"]) == (28, 26, None)
    assert answer["tree"]["name"] == "SPOTIFY TECHNOLOGY S.A" and answer["tree"]["subsidiaries"][0]["name"] == "Spotify AB"
    assert "other_figures" not in keys_everywhere(answer)


def test_a_company_in_no_group_has_no_tree(site, monkeypatch):
    site.company = "company_grinda_wardshus.json"
    monkeypatch.setattr(fetch, "fetch_group", lambda legal_id: (_ for _ in ()).throw(fetch.AllabolagNotFound("no group")))
    answer = api.company_network("5562514272")
    assert (answer["tree"], answer["companies_count"], answer["group_accounts"]) == (None, None, [])


def test_offices_and_events_use_the_sole_traders_code_where_a_company_has_its_number(site):
    site.company = "company_sole_trader_business.json"
    offices = api.company_offices("7VJQ7HRG1I5YIK9")
    events = api.company_events("7VJQ7HRG1I5YIK9")
    assert site.asked("fetch_offices") == site.asked("fetch_events") == ["82102215784110"]
    assert offices["org_number"] == events["org_number"] == "821022-XXXX"
    assert "82102215784110" not in json.dumps([offices, events])
    assert (offices["count"], len(offices["results"])) == (2, 2)
    assert (events["count"], events["history_years"]) == (3, {"from": 2016, "to": 2026})
    assert events["results"][0]["type"] == "signatory"


def test_an_unknown_company_is_not_found_on_every_company_endpoint(site, monkeypatch):
    monkeypatch.setattr(fetch, "fetch_company", lambda company: (_ for _ in ()).throw(fetch.AllabolagNotFound("x")))
    for endpoint in (api.company_details, api.company_financials, api.company_network, api.company_offices, api.company_events):
        with pytest.raises(fetch.AllabolagNotFound, match="company 2JZRZHCI5YH9X not found"):
            endpoint("2JZRZHCI5YH9X")


# ---- search --------------------------------------------------------------------------

def test_search_as_the_sites_search_box(site):
    answer = api.companies_search("Restauranger")
    assert site.asked("fetch_search") == [{"q": "Restauranger"}]
    assert answer["industry"] == {"code": "10006755", "name": "Restauranger"}
    assert (answer["search_by"], answer["status"], answer["sort"], len(answer["results"])) == ("auto", "active", "relevance", 25)
    assert answer["pagination"] == {"page": 1, "items_per_page": 25, "total_pages": 400, "total_count": 43043}
    assert answer["facets"]["counties"][0] == {"name": "Stockholm", "count": 10816}
    assert "birth_date" not in keys_everywhere(answer) and answer["results"][0]["contact_person"]["birth_year"] == 1961
    assert answer["results"][0]["website"] == "http://www.grindawardshus.se"


def test_each_list_of_the_search_page_has_its_own_page_param(site):
    by_name = api.companies_search("Restauranger", search_by="name", page=3, sort="revenueDesc", county="västra götaland",
                                   municipality="göteborg", city="Göteborg")
    assert site.asked("fetch_search")[-1] == {"q": "Restauranger", "sort": "revenueDesc", "county": "Västra Götaland",
                                              "municipality": "Göteborg", "postplace": "Göteborg", "nspage": 3}
    assert (by_name["industry"], by_name["sort"], by_name["pagination"]["total_count"]) == (None, "revenue_desc", 3736)
    inactive = api.companies_search("Restauranger", status="inactive", page=2)
    assert site.asked("fetch_search")[-1] == {"q": "Restauranger", "iapage": 2}
    assert inactive["pagination"] == {"page": 2, "items_per_page": 25, "total_pages": 7, "total_count": 155}
    assert {row["status"] for row in inactive["results"]} == {"inactive"}
    api.companies_search("Restauranger", page=2)
    assert site.asked("fetch_search")[-1] == {"q": "Restauranger", "page": 2}


def test_a_place_the_site_does_not_have_is_not_found(site):
    for kwargs in ({"county": "Narnia"}, {"municipality": "Narnia"}):
        with pytest.raises(fetch.AllabolagNotFound, match="/allabolag/locations/list"):
            api.companies_search("Restauranger", **kwargs)
    with pytest.raises(fetch.AllabolagNotFound, match="'Narnia' is not a Swedish county or municipality"):
        api.companies_list(location="Solna, Narnia")
    with pytest.raises(fetch.AllabolagNotFound):
        api.companies_insolvencies(location="Narnia")
    assert site.calls == []


def test_a_place_list_that_names_none_or_too_many_is_a_bad_request_not_a_404(site):
    from allabolag import refs
    for location in (",", ",".join(refs.MUNICIPALITIES[:11])):
        for endpoint in (api.companies_list, api.companies_new):
            with pytest.raises(ValueError) as refused:
                endpoint(location=location)
            assert not isinstance(refused.value, refs.UnknownPlace)       # route_glue: ValueError -> 400
    assert site.calls == []


def test_people_search_shares_the_search_page(site):
    site.search = "search_people_anders_svensson_page_2.json"
    answer = api.people_search("Anders Svensson", page=2)
    assert site.asked("fetch_search") == [{"q": "Anders Svensson", "bppage": 2}]
    assert answer["pagination"] == {"page": 2, "items_per_page": 25, "total_pages": 24, "total_count": 585}
    assert len(answer["results"]) == 25 and "birth_date" not in answer["results"][0]
    api.people_search("Anders Svensson")
    assert site.asked("fetch_search")[-1] == {"q": "Anders Svensson"}       # page 1 is the call companies/search makes


def test_suggestions(site):
    answer = api.companies_suggestions(query="spotify")
    assert (answer["query"], answer["count"], answer["results"][0]["name"]) == ("spotify", 5, "Spotify AB")


# ---- the lists -----------------------------------------------------------------------

def test_list_filters_become_the_sites_params(site):
    answer = api.companies_list(industry="restauranger", sni_code="55.101", location="solna, uppsala", postcode="111 20",
                                company_type="AB", has_phone=True, has_email=True, has_address=True, sort="profitDesc", page=3)
    assert site.asked("fetch_segmentation") == [{
        "proffIndustryCode": "10006755", "naceIndustry": "55.101", "location": "Solna,Uppsala,111 20", "companyType": "AB",
        "phone": "true", "email": "true", "postalAddress": "true", "sort": "profitDesc", "page": 3}]
    assert answer["industries"] == [{"code": "10006755", "name": "Restauranger"}]
    assert (answer["sort"], answer["pagination"]) == ("profit_desc", {"page": 3, "items_per_page": 10, "total_pages": 1000, "total_count": 10813})
    assert answer["filter_limits"]["employees"] == {"min": 0, "max": 100000}
    api.companies_list()
    assert site.asked("fetch_segmentation")[-1] == {}


def test_a_range_is_sent_with_both_ends_and_in_the_sites_thousands(site):
    # the site ignores a range with one end: the other is sent wide
    api.companies_list(revenue_min=1_500_000)
    assert site.asked("fetch_segmentation")[-1] == {"revenueFrom": 1500, "revenueTo": api.RANGE_CEILING}
    api.companies_list(revenue_max=1_500_500, profit_min=-2_000_001, profit_max=0)
    assert site.asked("fetch_segmentation")[-1] == {"revenueFrom": api.RANGE_FLOOR, "revenueTo": 1501, "profitFrom": -2001, "profitTo": 0}
    api.companies_list(employees_min=10)
    assert site.asked("fetch_segmentation")[-1] == {"numEmployeesFrom": 10, "numEmployeesTo": api.EMPLOYEES_CEILING}
    api.companies_list(employees_max=0)
    assert site.asked("fetch_segmentation")[-1] == {"numEmployeesFrom": 0, "numEmployeesTo": 0}


def test_an_industry_is_a_name_or_codes_from_the_sites_list(site):
    api.companies_list(industry="10006755, 10239424,10006755")
    assert site.asked("fetch_segmentation")[-1] == {"proffIndustryCode": "10006755,10239424"}
    api.companies_list(industry="Fastighetsbolag, lokaler")              # a name with a comma is one name
    assert site.asked("fetch_segmentation")[-1] == {"proffIndustryCode": "10002331"}
    with pytest.raises(fetch.AllabolagNotFound, match="No industry named 'Narnia'"):
        api.companies_list(industry="Narnia")
    with pytest.raises(fetch.AllabolagNotFound, match="No industry with the code 99999999"):
        api.companies_new(industry="10006755,99999999")


def test_insolvencies_and_new_companies(site):
    answer = api.companies_insolvencies(industry="Restauranger", location="stockholm", page=2)
    assert site.asked("fetch_liquidations") == [{"proffIndustryCode": "10006755", "location": "Stockholm", "page": 2}]
    assert list(answer) == ["industries", "location", "results", "statistics", "pagination"]
    assert answer["pagination"]["items_per_page"] == 10 and answer["pagination"]["total_pages"] == 1000
    assert len(answer["statistics"]["monthly_counts"]) == 36 and answer["results"][0]["insolvency"]
    new = api.companies_new()
    assert site.asked("fetch_establishments") == [{}]
    assert (new["industries"], new["location"], len(new["results"])) == (None, None, 10)
    assert "insolvency" not in new["results"][0] and "birth_date" not in keys_everywhere(new)


# ---- people, reference lists ---------------------------------------------------------

def test_person_details(site, monkeypatch):
    answer = api.person_details("10237483")
    assert (answer["id"], answer["roles_count"], answer["connections_count"]) == ("10237483", 7, 22)
    assert "birth_date" not in keys_everywhere(answer) and "other_figures" not in keys_everywhere(answer)
    monkeypatch.setattr(fetch, "fetch_person", lambda person: (_ for _ in ()).throw(fetch.AllabolagNotFound("x")))
    with pytest.raises(fetch.AllabolagNotFound, match="person 99999999 not found"):
        api.person_details("99999999")


def test_reference_lists(site):
    industries = api.industries_list()
    assert (industries["type"], industries["count"], industries["results"][0]) == ("industry", 712, {"code": "10000882", "name": "Advokatbyråer"})
    sni = api.industries_list(type="sni")
    assert (sni["type"], sni["count"]) == ("sni", 1883) and sni["results"][0]["code"]
    places = api.locations_list()
    assert places["count"] == 311 and places["results"][0] == {"name": "Blekinge", "type": "county", "county": "Blekinge"}


def test_paging_never_reports_more_pages_than_the_site_serves():
    assert api._pagination(1, 25, 1723, 43043, api.SEARCH_MAX_PAGES)["total_pages"] == 400
    assert api._pagination(2, 10, 0, 0, api.LIST_MAX_PAGES) == {"page": 2, "items_per_page": 10, "total_pages": 0, "total_count": 0}
