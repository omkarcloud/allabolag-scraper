"""Offline tests for allabolag/parsers.py and refs.py against the raw
captures in fixtures/ (taken 2026-12-02 through fetch.py, untrimmed).

    python -m pytest allabolag/test_parsers.py -q
"""
import gzip
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from allabolag import fetch, parsers, refs  # noqa: E402

FIXTURES = os.path.join(os.path.dirname(os.path.abspath(__file__)), "fixtures")


def raw(name):
    path = os.path.join(FIXTURES, name)
    if os.path.exists(path):
        with open(path, encoding="utf-8") as f:
            return f.read()
    with gzip.open(path + ".gz", "rt", encoding="utf-8") as f:
        return f.read()


def load(name):
    return json.loads(raw(name))


def company(name):
    return parsers.parse_company(load(name)["pageProps"])


def keys_everywhere(value, found=None):
    """Every dict key used anywhere inside a parsed answer."""
    found = set() if found is None else found
    if isinstance(value, dict):
        for key, item in value.items():
            found.add(key)
            keys_everywhere(item, found)
    elif isinstance(value, list):
        for item in value:
            keys_everywhere(item, found)
    return found


COMPANY_FIXTURES = ("company_spotify_ab.json", "company_grinda_wardshus.json", "company_centrum_bistro_kb.json",
                    "company_sole_trader_business.json", "company_sole_trader.json", "company_inactive.json",
                    "company_foreign_branch.json", "company_investor_group_parent.json")


# ---- a company -----------------------------------------------------------------------

def test_large_company_identity_and_latest_figures():
    c = company("company_spotify_ab.json")
    assert (c["id"], c["org_number"], c["name"]) == ("2K2GXM5I5YH40", "556703-7485", "Spotify AB")
    assert c["link"] == "https://www.allabolag.se/foretag/spotify-ab/stockholm/radio-tv-programbolag/2K2GXM5I5YH40"
    assert c["legal_id"] == "5567037485"
    assert (c["status"], c["company_type"], c["company_type_group"]) == ("active", "Aktiebolag", "limited_company")
    assert (c["registration_date"], c["foundation_date"], c["foundation_year"]) == ("2006-05-10", "2006-05-10", 2006)
    # the site publishes money in thousands: 114,518,989 thousand kronor is 114.5 billion
    assert (c["revenue"], c["net_profit"], c["currency"]) == (114518989000, 19299658000, "SEK")
    assert c["net_profit"] == c["accounts"][0]["income_statement"]["net_profit"]
    assert (c["employees"], c["employees_range"]) == (1271, None)
    assert c["share_capital"] == 11000
    assert c["estimated_revenue"] == {"min": 10000000000, "max": None, "year": 2025}
    assert (c["accounts_year"], c["accounts_period"]) == (2025, None)
    assert (round(c["latitude"], 3), round(c["longitude"], 3)) == (59.331, 18.068)
    assert c["sni_codes"] == [{"code": "60100", "name": "Radiosändning och distribution av ljudinspelningar"}]
    assert c["main_industry"] == "Radio, TV-programbolag"
    assert c["industries"][0] == {"code": "10006560", "name": "Radio, TV-programbolag"}
    assert (c["is_registered_for_vat"], c["is_registered_for_f_tax"], c["is_registered_for_payroll_tax"]) == (True, True, True)
    assert c["group"] == {"companies_count": 28, "subsidiaries_count": 26, "parent": None}
    assert c["vehicles_count"] == 1
    assert c["annual_report_periods"] == ["2025-12", "2024-12", "2023-12", "2022-12", "2021-12"]
    assert c["offices"] == [{"id": "51999415", "name": "Gbg"}, {"id": "59006619", "name": "Urban Escape"}]
    assert c["announcements"][0] == {"date": "2026-06-10", "type": "registered_annual_report", "text": "Årsredovisning"}


def test_large_company_board():
    c = company("company_spotify_ab.json")
    assert (c["roles_count"], len(c["roles"])) == (8, 8)
    chair = c["roles"][0]
    assert chair == {"type": "person", "id": "10237483", "name": "Carl Peter Christian Luiga", "role": "Ordförande",
                     "group": "board", "birth_year": 1968, "birth_date": "1968-05-03", "is_identity_protected": False,
                     "link": "https://www.allabolag.se/befattning/carl-peter-christian-luiga/-/10237483"}
    protected = [role for role in c["roles"] if role["is_identity_protected"]]
    assert protected and all(role["name"] is None for role in protected)      # "Personuppgift Skyddad" is not a name
    firm = [role for role in c["roles"] if role["type"] == "company"]
    assert firm == [{"type": "company", "id": "5560535873", "name": "Ernst & Young Aktiebolag", "role": "Revisor",
                     "group": "audit", "birth_year": None, "birth_date": None, "is_identity_protected": False,
                     "link": "https://www.allabolag.se/foretag/ernst-young-aktiebolag/-/-/5560535873"}]
    assert {role["group"] for role in c["roles"]} == {"board", "audit", "other"}
    assert "group" not in c["contact_person"]
    assert c["signatory_rules"][0] == "Firman tecknas av styrelsen"


def test_accounts_years_sections_and_units():
    c = company("company_spotify_ab.json")
    assert [year["year"] for year in c["accounts"]] == [2025, 2024, 2023, 2022, 2021]
    assert [year["year"] for year in c["group_accounts"]] == [2025, 2024, 2023]
    year = c["accounts"][0]
    assert (year["period"], year["period_start"], year["period_end"], year["months"]) == ("2025-12", "2025-01-01", "2025-12-31", 12)
    assert (year["currency"], year["remark"], year["is_combined"]) == ("SEK", "converted_from_euro", False)
    assert set(year) >= {"salaries_and_dividend", "income_statement", "balance_sheet", "key_figures", "other_figures"}
    assert [len(year[section]) for section, _ in refs.ACCOUNT_SECTIONS] == [3, 12, 17, 9]
    assert year["income_statement"]["revenue"] == 114518989000              # money: thousands -> full units
    assert year["income_statement"]["net_profit"] == 19299658000
    assert year["balance_sheet"]["total_assets"] == year["balance_sheet"]["total_equity_and_liabilities"] == 108254618000
    assert year["key_figures"] == {"profit_margin_pct": 20.3, "quick_ratio_pct": 186.4, "equity_ratio_pct": 60.1,
                                   "debt_to_equity_ratio": 0.66, "return_on_equity_pct": 34.2,
                                   "return_on_total_capital_pct": 21.4, "employees": 1271,
                                   "personnel_cost_per_employee": 3289000, "ebitda": 13020137000}
    assert year["salaries_and_dividend"] == {"salaries_board_and_ceo": 39412000, "salaries_other": 1528104000, "proposed_dividend": 0}
    # what the accounts tab does not list stays apart, as the site writes it
    others = {figure["code"]: figure for figure in year["other_figures"]}
    assert others["AK"] == {"code": "AK", "name": "Aktiekapital", "value": 119}
    assert not set(others) & refs.SHOWN_ACCOUNT_CODES


def test_advertiser_listing_carries_contacts_and_marketing_text():
    c = company("company_grinda_wardshus.json")
    assert (c["phone"], c["legal_phone"], c["website"]) == ("08 54249491", "0854249491", "http://www.grindawardshus.se")
    assert c["social"]["facebook"] == "https://www.facebook.com/GrindaWardshus/" and c["social"]["twitter"] == "https://twitter.com/Grinda_se"
    assert c["description"].startswith("Konferera mera!") and "<" not in c["description"]
    assert c["keywords"][:3] == ["Skärgård", "Sista minuten", "Värdshus"]
    assert c["alternative_names"] == [{"name": "Grinda Stugby och Vandrarhem",
                                       "description": "För den del av verksamheten som avser hotellrörelse."}]
    assert c["address"] == {"street": "Bryggpost Grinda S.", "postcode": "185 99", "city": "Vaxholm"}
    assert c["postal_address"] is None
    assert c["legal_address"] == c["legal_postal_address"] == {"street": "Värmdö Grinda 206", "postcode": "185 99", "city": "Vaxholm"}
    assert (c["county"], c["municipality"]) == ("Stockholm", "Värmdö")
    assert c["domicile"] == {"county": "Stockholms Län", "municipality": "Värmdö"}
    assert c["certificates"] == [{"type": "uc_sigill", "level": 5, "start_date": "2026-12-02"}]
    assert c["shareholders"] == [{"name": "Jan Stefan Pfister", "share_pct": None, "shares": 1, "id": None}]
    assert c["shareholders_count"] == 1
    assert c["estimated_revenue"] == {"min": 20000000, "max": 49999000, "year": 2025}
    assert c["share_capital"] == 126000
    assert c["trademarks_count"] == 1
    assert c["trademarks"][0] == {"title": "Skagen Pizza", "type": "word", "registration_number": "617394",
                                  "registration_date": "2021-10-07", "expiry_date": "2031-08-21",
                                  "application_number": "2021-05737", "application_date": "2021-08-21",
                                  "image": None, "case_link": None}
    assert c["group"] is None


def test_partnership_with_contact_people_pictures_and_a_head_count_band():
    c = company("company_centrum_bistro_kb.json")
    assert (c["company_type"], c["company_type_group"]) == ("Kommanditbolag", "partnership")
    assert (c["employees"], c["employees_range"]) == (None, "1-4")
    assert (c["email"], c["website"]) == ("info@centrumbistro.se", "http://www.centrumbistro.se")
    assert c["contact_persons"] == [{"name": "Lena Berg", "role": None, "phone": "0175 73620", "email": "info@centrumbistro.se"}]
    assert c["external_links"][1] == {"link": "https://www.facebook.com/CentrumBistro/", "description": "Facebook"}
    assert c["logo"] == "https://www.allabolag.se/imagine/cache/7080732_original.jpg"
    assert len(c["images"]) == 3 and c["images"][0].endswith("/6999935_original.jpg")
    # a postcode written without its space gets the usual form
    assert c["address"] == {"street": "Köpmannagatan 3", "postcode": "762 31", "city": "RIMBO"}
    assert c["accounts"] == [] and c["revenue"] is None
    assert [role["role"] for role in c["roles"]] == ["Komplementär", "Kommanditdelägare"]


def test_sole_trader_number_is_printed_as_the_site_prints_it():
    business = company("company_sole_trader_business.json")
    assert (business["id"], business["org_number"], business["name"]) == ("7VJQ7HRG1I5YIK9", "821022-XXXX", "Škornja Film")
    assert business["legal_id"] == "82102215784110"            # what the site's own calls take; never returned
    assert (business["unit_type"], business["unit_id"]) == ("registered", "22220002010161")
    assert business["main_office"] == {"id": "82102215784110", "name": "Mirza Skornja",
                                       "link": "https://www.allabolag.se/foretag/mirza-skornja/-/-/82102215784110"}
    assert business["contact_person"]["role"] == "Innehavare"
    assert business["is_registered_for_payroll_tax"] is False
    owner = company("company_sole_trader.json")
    assert (owner["id"], owner["org_number"], owner["name"]) == ("T3P8JGM26I5YIK9", "821022-XXXX", "Mirza Skornja")
    assert owner["offices"][1] == {"id": "22220002010161", "name": "Škornja Film"}
    assert owner["company_type_group"] == "sole_trader"


def test_deregistered_company_is_the_sparse_record():
    c = company("company_inactive.json")
    assert (c["id"], c["org_number"]) == ("9697176817", "969717-6817")       # no id of its own: the number stands in
    assert (c["status"], c["status_date"]) == ("inactive", "2025-12-29")
    assert c["status_description"] == "Avregistrering avslutad - Verksamhet har upphört"
    assert c["status_remarks"] == [{"description": "Avregistrering avslutad - Verksamhet har upphört", "date": "2025-12-29"}]
    for empty in ("phone", "email", "website", "social", "address", "revenue", "net_profit", "employees", "contact_person", "group", "logo"):
        assert c[empty] is None, empty
    for empty in ("accounts", "group_accounts", "roles", "trademarks", "keywords", "offices", "images", "certificates"):
        assert c[empty] == [], empty
    assert (c["is_registered_for_vat"], c["is_registered_for_f_tax"]) == (False, False)


def test_foreign_branch_and_group_parent():
    branch = company("company_foreign_branch.json")
    assert (branch["company_type"], branch["company_type_group"]) == ("Utländsk juridisk person", "other")
    assert branch["postal_address"] == {"street": "33 Boulevard Prince Henri L-1724 Luxembourg", "postcode": None, "city": None}
    parent = company("company_investor_group_parent.json")
    assert parent["company_type"] == "Publikt aktiebolag"
    assert parent["group"] == {"companies_count": 191, "subsidiaries_count": 6, "parent": None}
    assert parent["share_capital"] == 4794844000
    assert len(parent["group_accounts"]) == 5


@pytest.mark.parametrize("name", COMPANY_FIXTURES)
def test_every_company_record_has_the_same_keys_and_clean_values(name):
    c = company(name)
    assert set(c) == set(company("company_spotify_ab.json"))
    assert c["id"] and c["org_number"] and c["name"] and c["link"].startswith("https://www.allabolag.se/foretag/")
    text = json.dumps(c, ensure_ascii=False)
    assert "<p>" not in text and "&amp;" not in text and "proff-api" not in text
    assert not [key for key in keys_everywhere(c) if key != key.lower() or key == "url"]


def test_the_page_carries_the_same_record_as_its_data_route():
    document = fetch._embedded(raw("company_page_grinda_wardshus.html"))
    assert document["page"] == "/company/[companyId]"
    from_page = parsers.parse_company(document["props"]["pageProps"])
    from_route = company("company_grinda_wardshus.json")
    assert from_page == from_route


def test_not_found_answers():
    assert load("company_not_found.json") == {"notFound": True}
    assert fetch._embedded(raw("company_page_not_found.html"))["page"] == "/404"
    assert fetch._embedded(raw("old_build_id_404_page.html"))["page"] == "/404"     # an old build id: a page, not JSON
    redirect = load("company_org_number_redirect.json")["pageProps"]
    assert redirect["__N_REDIRECT_STATUS"] == 302
    assert refs.path_id(redirect["__N_REDIRECT"]) == "2JZRZHCI5YH9F"


# ---- the search page -----------------------------------------------------------------

def test_search_that_names_an_industry():
    props = load("search_industry_restauranger.json")["pageProps"]
    found = parsers.parse_search(props, "companies")
    assert found["industry"] == {"code": "10006755", "name": "Restauranger"}
    assert (found["total_count"], found["total_pages"], found["page"], len(found["results"])) == (43043, 400, 1, 25)
    row = found["results"][0]
    assert (row["id"], row["org_number"], row["name"]) == ("2JZRZHCI5YH9F", "556251-4272", "Grinda Wärdshus AB")
    assert row["link"] == "https://www.allabolag.se/foretag/grinda-w%C3%A4rdshus-ab/vaxholm/restauranger/2JZRZHCI5YH9F"
    assert (row["status"], row["phone"], row["website"]) == ("active", "08 54249491", "http://www.grindawardshus.se")
    # a search row's profit is the profit after financial items (2,567 thousand in Grinda's accounts), not the net profit
    assert (row["revenue"], row["profit_after_financial_items"], row["net_profit"]) == (39333000, 2567000, None)
    assert (row["currency"], row["employees"]) == ("SEK", 19)
    assert (row["accounts_year"], row["accounts_period"]) == (2025, "2025-12")
    assert row["contact_person"] == {"type": "person", "id": "10546585", "name": "Jan Stefan Pfister",
                                     "role": "Verkställande direktör", "birth_year": 1961, "birth_date": "1961-07-28",
                                     "is_identity_protected": False,
                                     "link": "https://www.allabolag.se/befattning/jan-stefan-pfister/-/10546585"}
    assert row["industries"] == [{"code": "10006755", "name": "Restauranger"}, {"code": "10239424", "name": "Hotell"}]
    assert row["logo"] == "https://www.allabolag.se/imagine/cache/6978533_original.jpg"
    assert row["certificates"][0]["type"] == "uc_sigill"
    # an entity in a description is plain text here
    assert any(r["description"] and "&amp;" not in r["description"] for r in found["results"])
    facets = found["facets"]
    assert facets["counties"][0] == {"name": "Stockholm", "count": 10816}
    assert (len(facets["counties"]), len(facets["municipalities"]), len(facets["cities"]), len(facets["industries"])) == (21, 290, 100, 100)


def test_search_by_name_and_deregistered_rows_share_one_shape():
    props = load("search_industry_restauranger.json")["pageProps"]
    by_name = parsers.parse_search(props, "companiesByName")
    assert (by_name["total_count"], by_name["total_pages"]) == (3736, 150)
    assert by_name["results"][0]["name"] == "QSC Restauranger AB"
    assert (round(by_name["results"][0]["latitude"], 2), round(by_name["results"][0]["longitude"], 2)) == (59.6, 16.53)
    inactive = parsers.parse_search(props, "inactiveCompanies")
    assert (inactive["total_count"], inactive["total_pages"], len(inactive["results"])) == (155, 7, 25)
    assert inactive["facets"] == {"industries": [], "counties": [], "municipalities": [], "cities": []}
    row = inactive["results"][0]
    assert (row["id"], row["org_number"], row["status"]) == ("9697176817", "969717-6817", "inactive")
    assert (row["company_type"], row["registration_date"], row["status_date"]) == ("Handelsbolag", "2006-03-18", "2025-12-29")
    assert row["status_description"] == "Avregistrering avslutad - Verksamhet har upphört"
    with_accounts = next(r for r in inactive["results"] if r["revenue"] is not None)
    assert with_accounts["profit_after_financial_items"] is None and with_accounts["net_profit"] is not None
    ended = next(r for r in inactive["results"] if r["insolvency"])
    assert set(ended["insolvency"]) == {"status", "code", "date"} and ended["insolvency"]["code"] == "ended"
    assert set(row) == set(by_name["results"][0])


def test_search_for_a_name_and_for_an_organisation_number():
    names = parsers.parse_search(load("search_name_spotify.json")["pageProps"], "companies")
    assert names["industry"] is None and names["total_count"] == 42
    assert [row["name"] for row in names["results"][:2]] == ["Spotify AB", "SPOTIFY TECHNOLOGY S.A."]
    number = parsers.parse_search(load("search_org_number.json")["pageProps"], "companies")
    assert (number["total_count"], [row["org_number"] for row in number["results"]]) == (1, ["556703-7485"])


def test_search_with_no_result_and_past_the_end():
    props = load("search_no_results.json")["pageProps"]
    for which in ("companies", "companiesByName", "inactiveCompanies"):
        found = parsers.parse_search(props, which)
        assert (found["total_count"], found["total_pages"], found["results"]) == (0, 0, [])
    assert parsers.parse_people_search(props)["results"] == []
    past = parsers.parse_search(load("search_past_end.json")["pageProps"], "companies")
    assert (past["total_count"], past["total_pages"], past["page"], past["results"]) == (392, 16, 17, [])


def test_people_search():
    found = parsers.parse_people_search(load("search_people_anders_svensson_page_2.json")["pageProps"])
    assert (found["total_count"], found["total_pages"], found["page"], len(found["results"])) == (585, 24, 2, 25)
    person = found["results"][0]
    assert set(person) == {"id", "name", "link", "gender", "birth_year", "birth_date", "age", "roles_count", "is_identity_protected"}
    assert person["link"].startswith("https://www.allabolag.se/befattning/") and person["link"].endswith("/-/" + person["id"])
    assert person["gender"] in ("male", "female", None) and isinstance(person["birth_year"], int)
    assert person["birth_date"][:4] == str(person["birth_year"])


# ---- the lists -----------------------------------------------------------------------

def test_filter_list_rows():
    found = parsers.parse_list(load("list_restaurants_stockholm_by_revenue.json")["pageProps"])
    assert (found["total_count"], found["total_pages"], found["page"], found["items_per_page"], len(found["results"])) == (10813, 1000, 1, 10, 10)
    row = found["results"][0]
    assert (row["name"], row["org_number"], row["revenue"], row["employees"]) == ("Circle K Sverige AB", "556000-6834", 43247000000, 1503)
    assert [r["revenue"] for r in found["results"]] == sorted((r["revenue"] for r in found["results"]), reverse=True)
    assert row["county"] == "Stockholm" and row["foundation_date"] == "1897-05-10"
    assert row["net_profit"] == 841000000 and "profit" not in row
    assert row["phone"] and row["people"] and row["sni_codes"][0]["code"].isdigit()
    assert {"type", "id", "name", "role", "birth_year", "link"} <= set(row["people"][0])
    assert found["filter_limits"] == {"revenue": {"min": -174429000, "max": 283749000000},
                                      "profit": {"min": -157245328000, "max": 124956000000},
                                      "employees": {"min": 0, "max": 100000}}


def test_filter_list_shows_a_sole_traders_business_under_a_masked_number():
    found = parsers.parse_list(load("list_unfiltered.json")["pageProps"])
    assert found["total_count"] == 2084776
    business = next(row for row in found["results"] if row["unit_type"] == "registered")
    assert business["org_number"].endswith("-XXXX") and business["id"].isdigit()
    assert business["main_office"]["link"].startswith("https://www.allabolag.se/foretag/")
    assert business["people"][0]["role"] == "Innehavare"
    assert len({frozenset(row) for row in found["results"]}) == 1          # one shape for every row


def test_filter_list_with_no_result_and_past_the_end():
    empty = parsers.parse_list(load("list_no_results.json")["pageProps"])
    assert (empty["total_count"], empty["total_pages"], empty["results"]) == (0, 0, [])
    past = parsers.parse_list(load("list_past_end.json")["pageProps"])
    assert (past["total_count"], past["total_pages"], past["page"], past["results"]) == (47, 5, 6, [])


def test_insolvency_list():
    found = parsers.parse_register_list(load("insolvencies.json")["pageProps"], "liquidations")
    assert (found["total_pages"], found["page"], len(found["results"])) == (1000, 1, 10)
    assert found["total_count"] > 30000
    row = found["results"][0]
    assert row["insolvency"]["status"] in ("Konkurs avslutad", "Konkurs inledd", "Likvidation beslutad", "Likvidation avslutad")
    assert row["insolvency"]["date"][:4] == "2026" and row["registration_date"][4] == "-"
    assert row["company_type"] and row["company_type_group"] in ("limited_company", "partnership", "sole_trader", "other")
    assert isinstance(row["is_registered_for_f_tax"], bool) and isinstance(row["is_registered_for_payroll_tax"], bool)
    assert (row["name"], row["revenue"], row["net_profit"]) == ("Tälje Entreprenad & Bemanning AB", 4555000, -411000)
    months = found["statistics"]["monthly_counts"]
    assert len(months) == 36 and months[0] == {"month": "2024-01", "count": 73}
    filtered = parsers.parse_register_list(load("insolvencies_restaurants_stockholm.json")["pageProps"], "liquidations")
    assert {row["county"] for row in filtered["results"]} == {"Stockholm"}
    assert all("Restauranger" in [i["name"] for i in row["industries"]] for row in filtered["results"])
    past = parsers.parse_register_list(load("insolvencies_past_end.json")["pageProps"], "liquidations")
    assert past["results"] == [] and past["total_count"] > 0


def test_new_company_list_rows_leave_out_what_a_new_company_cannot_have():
    found = parsers.parse_register_list(load("new_companies.json")["pageProps"], "establishments")
    assert (found["total_pages"], len(found["results"])) == (1000, 10) and found["total_count"] > 200000
    row = found["results"][0]
    assert not {"insolvency", "phone", "revenue", "net_profit", "currency", "accounts_year"} & set(row)
    assert row["registration_date"].startswith("2026-") and row["status"] == "active"
    assert row["people"] and row["people"][0]["link"].startswith("https://www.allabolag.se/befattning/")
    assert len(found["statistics"]["monthly_counts"]) == 13
    solna = parsers.parse_register_list(load("new_companies_solna.json")["pageProps"], "establishments")
    assert {row["municipality"] for row in solna["results"]} == {"Solna"}


# ---- a person ------------------------------------------------------------------------

def test_person_with_one_company():
    p = parsers.parse_person(load("person_jan_stefan_pfister.json"))
    assert (p["id"], p["name"], p["gender"], p["birth_year"], p["birth_date"], p["roles_count"]) == \
        ("10546585", "Jan Stefan Pfister", "male", 1961, "1961-07-28", 3)
    assert p["link"] == "https://www.allabolag.se/befattning/jan-stefan-pfister/-/10546585"
    assert [role["role"] for role in p["roles"]] == ["Ordförande", "Verkställande direktör", "Ledamot"]
    role = p["roles"][0]
    assert role["company"] == {"org_number": "556251-4272", "name": "Grinda Wärdshus AB",
                               "link": "https://www.allabolag.se/foretag/grinda-w%C3%A4rdshus-ab/-/-/5562514272",
                               "status": "active", "status_description": None, "status_date": None,
                               "employees": 19, "employees_range": None}
    assert role["accounts"][0] == {"year": 2025, "period": "2025-12", "currency": "SEK", "revenue": 39333000,
                                   "profit_margin_pct": 6.5, "other_figures": []}
    assert (p["connections_count"], len(p["connections"])) == (4, 4)
    assert set(p["connections"][0]) == {"id", "name", "link", "gender", "shared_companies_count", "is_identity_protected"}
    assert p["industries"] == [{"code": "10239424", "name": "Hotell"}]
    # the same object sits in the person page's data (the fallback of the call)
    from_page = parsers.parse_person(load("person_page_data.json")["pageProps"]["rolePerson"])
    assert from_page == p


def test_person_with_many_roles_and_a_protected_identity():
    many = parsers.parse_person(load("person_many_roles.json"))
    assert (many["roles_count"], len(many["roles"]), many["connections_count"], len(many["industries"])) == (7, 7, 22, 6)
    assert {"Spotify AB", "Axfood AB"} <= {role["company"]["name"] for role in many["roles"]}
    hidden = parsers.parse_person(load("person_protected_identity.json"))
    assert (hidden["name"], hidden["is_identity_protected"], hidden["birth_year"]) == (None, True, 1976)
    assert hidden["link"] == "https://www.allabolag.se/befattning/-/-/10339338"
    assert raw("person_not_found.json") == "null"


# ---- the JSON calls ------------------------------------------------------------------

def test_group_tree():
    group = parsers.parse_group(load("group_spotify.json"))
    assert group["companies_count"] == 28 and group["group_accounts"] == []
    top = group["tree"]
    assert (top["name"], top["country_code"], top["org_number"], top["owned_pct"]) == ("SPOTIFY TECHNOLOGY S.A", "LU", None, None)
    spotify = top["subsidiaries"][0]
    assert (spotify["name"], spotify["org_number"], spotify["owned_pct"], spotify["employees"]) == ("Spotify AB", "556703-7485", 100, 1271)
    assert spotify["link"] == "https://www.allabolag.se/foretag/spotify-ab/-/-/5567037485"
    assert len(spotify["subsidiaries"]) == 26
    year = spotify["accounts"][0]
    assert (year["year"], year["period_start"], year["remark"], year["revenue"]) == (2025, "2025-01-01", "converted_from_euro", 114518989000)
    assert {figure["code"] for figure in year["other_figures"]} >= {"DR", "SED"}
    assert load("group_not_found.json")["name"] == "NotFoundError"


def test_offices():
    offices = parsers.parse_offices(load("offices_spotify.json"))
    assert [(o["id"], o["name"], o["type"], o["is_headquarters"]) for o in offices] == \
        [("59006619", "Urban Escape", "workplace", True), ("51999415", "Gbg", "workplace", False)]
    assert offices[0]["address"] == {"street": "Regeringsgatan 19 5tr", "postcode": "111 53", "city": "Stockholm"}
    assert (offices[0]["status"], offices[0]["county"]) == ("active", "Stockholm")
    assert round(offices[0]["latitude"]) == 59 and round(offices[0]["longitude"]) == 18
    assert parsers.parse_offices(load("offices_none.json")) == []


def test_events_keep_what_changed():
    raw_events = load("events_grinda_wardshus.json")
    events = parsers.parse_events(raw_events)
    assert [(e["date"], e["type"], e["source"], e["change"]) for e in events][:2] == \
        [("2026-09-21", "signatory", "Bolagsverket", "update"), ("2026-09-21", "roles_change", "Bolagsverket", "update")]
    assert events[0]["details"]["signatory_text"].startswith("Firman tecknas av styrelsen\n")
    joined = events[1]["details"]["roles_in"][0]
    assert joined == {"person_name": "Hansson Pfister, Hugo Folke Otto",
                      "roles": [{"code": "BOARD_MEMBER", "description": "Styrelseledamot", "description_short": "LE", "group": "Board"}]}
    assert parsers.parse_event_years(raw_events) == {"from": 2016, "to": 2026}
    ended = parsers.parse_events(load("events_inactive.json"))
    assert ended[0]["details"] == {"tax": {"is_active": False, "end_date": "2025-12-31",
                                           "end_reasons": [{"code": "OWN_REQUEST", "description": "Egen begäran"}]}}
    assert ended[1]["type"] == "deregistration" and ended[2]["details"]["vat"]["number"] == "SE969717681701"
    new = parsers.parse_events(load("events_new_company.json"))
    assert new[0]["details"] == {"is_public_company": False} and new[2]["details"] == {"name": "sodec Business & Ekonomi AB"}
    # an industry the site names by its code alone gets the shape of the others
    industries = next(e for e in parsers.parse_events(load("events_circle_k.json")) if e["type"] == "industry")["details"]["industries"]
    assert industries[0]["detailed_group"] == {"code": "47300", "description": "Specialiserad detaljhandel med drivmedel"}
    assert industries[1]["detailed_group"] == {"code": "46810", "description": None}


def test_suggestions():
    rows = parsers.parse_suggestions(load("suggestions_spotify.json"))
    assert len(rows) == 5
    assert rows[0] == {"id": "2K2GXM5I5YH40", "org_number": "556703-7485", "name": "Spotify AB",
                       "link": "https://www.allabolag.se/foretag/spotify-ab/stockholm/-/2K2GXM5I5YH40",
                       "address": {"street": "Regeringsgatan 19 5tr", "postcode": "111 53", "city": "Stockholm"},
                       "has_accounts": True}
    assert rows[2]["address"] is None
    assert parsers.parse_suggestions(load("suggestions_none.json")) == []
    assert "at least 2 chars" in load("suggestions_one_letter.json")["error"]


def test_reference_lists():
    industries = parsers.parse_industries(load("industries.json"))
    assert len(industries) == 712 and industries[0] == {"code": "10000882", "name": "Advokatbyråer"}
    assert {"code": "10006755", "name": "Restauranger"} in industries
    sni = parsers.parse_sni_codes(load("sni_codes.json"))
    assert len(sni) == 1883
    assert {"code": "55.101", "name": "Hotellverksamhet med restaurangrörelse", "parent_code": "55.10",
            "parent_name": "Hotellverksamhet"} in sni
    places = parsers.parse_locations(load("locations.json"))
    assert len(places) == 311
    assert places[0] == {"name": "Blekinge", "type": "county", "county": "Blekinge"}
    assert {"name": "Solna", "type": "municipality", "county": "Stockholm"} in places
    # the tables the schemas check a place against are this list
    assert {p["name"] for p in places if p["type"] == "county"} == set(refs.COUNTIES)
    assert [p["name"] for p in places if p["type"] == "municipality"] == list(refs.MUNICIPALITIES)
    assert load("build_id.json")["buildId"]


# ---- values --------------------------------------------------------------------------

def test_value_helpers():
    assert parsers._money("39333") == 39333000 and parsers._money("-411") == -411000 and parsers._money(None) is None
    assert parsers._money("0.5") == 500 and parsers._money("x") is None
    assert parsers._date("23.11.1984") == parsers._date("1984-11-23") == "1984-11-23" and parsers._date(None) is None
    assert parsers._headcount("19") == (19, None) and parsers._headcount("1-4") == (None, "1-4")
    assert parsers._headcount("10000-") == (None, "10000+") and parsers._headcount(None) == (None, None)
    assert parsers._period("2025-12") == (2025, "2025-12") and parsers._period("2025") == (2025, None) and parsers._period(None) == (None, None)
    assert parsers._estimated_revenue("100 - 199", 2025) == {"min": 100000, "max": 199000, "year": 2025}
    assert parsers._estimated_revenue("> 10000000", 2025) == {"min": 10000000000, "max": None, "year": 2025}
    assert parsers._estimated_revenue(None, None) is None
    assert parsers._sni(["55101 Hotellverksamhet med restaurangrörelse"]) == [{"code": "55101", "name": "Hotellverksamhet med restaurangrörelse"}]
    assert parsers.parse_address({"addressLine": None, "zipCode": None}) is None
    assert parsers.parse_address({"boxAddressLine": "Box 12", "zipCode": "10139", "postPlace": "Stockholm"}) == \
        {"street": "Box 12", "postcode": "101 39", "city": "Stockholm"}


def test_parsers_survive_empty_and_junk_input():
    assert parsers.parse_company({})["id"] is None and parsers.parse_company(None)["accounts"] == []
    assert parsers.parse_search({}, "companies")["results"] == [] and parsers.parse_people_search(None)["results"] == []
    assert parsers.parse_list({})["results"] == [] and parsers.parse_register_list({}, "liquidations")["results"] == []
    assert parsers.parse_person({})["roles"] == [] and parsers.parse_offices(None) == [] and parsers.parse_events({}) == []
    assert parsers.parse_suggestions(None) == [] and parsers.parse_industries("x") == [] and parsers.parse_locations([]) == []
    assert parsers.parse_group({})["companies_count"] == 1


# ---- refs ----------------------------------------------------------------------------

def test_company_refs():
    for given in ("556251-4272", "5562514272", "https://www.allabolag.se/5562514272", "allabolag.se/5562514272"):
        assert refs.resolve_company(given) == "5562514272"
    for given in ("2JZRZHCI5YH9F", "2jzrzhci5yh9f",
                  "https://www.allabolag.se/foretag/grinda-w%C3%A4rdshus-ab/vaxholm/restauranger/2JZRZHCI5YH9F",
                  "https://www.allabolag.se/bokslut/grinda-wc3a4rdshus-ab/vaxholm/restauranger/2JZRZHCI5YH9F?x=1",
                  "https://www.allabolag.se/h%C3%A4ndelser/a/b/c/2JZRZHCI5YH9F", "www.allabolag.se/company/2JZRZHCI5YH9F"):
        assert refs.resolve_company(given) == "2JZRZHCI5YH9F"
    assert refs.resolve_company("82102215784110") == "82102215784110"
    assert refs.resolve_company("2K483ZZI5YH40-1") == "2K483ZZI5YH40-1"
    for bad in ("abc", "", "https://example.com/foretag/a/b/c/2JZRZHCI5YH9F", "https://www.allabolag.se/branscher",
                "https://www.allabolag.se/befattning/jan-stefan-pfister/-/10546585", "12345"):
        with pytest.raises(ValueError):
            refs.resolve_company(bad)


def test_person_refs():
    for given in ("10546585", "https://www.allabolag.se/befattning/jan-stefan-pfister/-/10546585",
                  "https://www.allabolag.se/n%C3%A4tverks%C3%B6k/jan-stefan-pfister/-/10546585"):
        assert refs.resolve_person(given) == "10546585"
    for bad in ("abc", "2JZRZHCI5YH9F", "https://www.allabolag.se/foretag/a/b/c/2JZRZHCI5YH9F", "https://example.com/befattning/a/-/1"):
        with pytest.raises(ValueError):
            refs.resolve_person(bad)


def test_what_the_site_prints_and_its_links():
    assert refs.org_number("5562514272") == refs.org_number("556251-4272") == "556251-4272"
    assert refs.org_number("82102215784110") == "821022-XXXX"
    assert refs.org_number(None) is None and refs.org_number("12") is None
    assert refs.company_link("X1", "sodec Business & Ekonomi AB") == "https://www.allabolag.se/foretag/sodec-business-ekonomi-ab/-/-/X1"
    assert refs.company_link(None, "x") is None and refs.person_link(None) is None
    assert refs.logo_link(None) is None and refs.trademark_image_link("1.jpg") == "https://www.allabolag.se/images/trademark/1.jpg"


def test_places_and_codes_are_put_in_the_sites_spelling():
    assert refs.county("västra götaland") == refs.county("Västra Götalands län") == "Västra Götaland"
    assert refs.county("Stockholms län") == "Stockholm" and refs.municipality("solna") == "Solna"
    assert refs.places("solna, Uppsala,solna") == "Solna,Uppsala" and refs.places("Gotlands län") == "Gotland"
    assert refs.city("kista") == "Kista" and refs.city("VÄSTRA FRÖLUNDA") == "Västra Frölunda"
    assert refs.city("Stockholm-Globen") == "Stockholm-Globen" and refs.city("stockholm-globen") == "Stockholm-Globen"
    assert refs.postcode("11120") == refs.postcode("111 20") == "111 20"
    assert refs.sni_code("55101") == refs.sni_code("55.101") == "55.101" and refs.sni_code("55, 56110") == "55,56.110"
    for call, bad in ((refs.county, "Narnia"), (refs.municipality, "Narnia"), (refs.places, "Solna, Narnia"), (refs.places, ""),
                      (refs.postcode, "abc"), (refs.postcode, "1234"), (refs.sni_code, "abc"), (refs.sni_code, "5")):
        with pytest.raises(ValueError):
            call(bad)
    assert len(refs.COUNTIES) == 21 and len(refs.MUNICIPALITIES) == 290
    assert len(refs.SHOWN_ACCOUNT_CODES) == 41 and len(refs.COMPANY_TYPES) == 51
