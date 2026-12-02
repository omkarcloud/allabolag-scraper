"""The /allabolag/* endpoint functions (route_glue's route_table calls them
with the schema's loaded kwargs).

Caching (cache.cached_call) sits here, on the upstream pieces, so endpoints
that read the same thing pay one fetch:

  allabolag.company       a company's parsed page record: companies/details
                          and companies/financials are cut from it, and
                          network / offices / events take the company's
                          organisation number from it (the site's calls for
                          those take nothing else)
  allabolag.search_page   one search page of the site, which answers its
                          three company lists and its people at once:
                          companies/search and people/search for one query
                          share it
  allabolag.industries    the site's industry list: companies/list,
                          companies/insolvencies and companies/new look an
                          industry's code up in it, industries/list returns it

Three values the site's data carries and its pages do not show are cut
here, after the cache, by config switch: the day and month of a birth
(ALLABOLAG_BIRTH_DATES), owners' names (ALLABOLAG_SHAREHOLDER_NAMES) and
the account figures its accounts tab leaves out (ALLABOLAG_UNLISTED_FIGURES).
"""
import math

import config
from allabolag import cache_config as ttl
from allabolag import fetch, parsers, refs
from allabolag.fetch import AllabolagNotFound
from cache import cached_call

SEARCH_PAGE_SIZE = 25           # the site's own page sizes
PEOPLE_PAGE_SIZE = 25
LIST_PAGE_SIZE = 10
REGISTER_PAGE_SIZE = 10
SEARCH_MAX_PAGES = 400          # the site serves 10,000 rows of a search (page 401 answers HTTP 500, 2026-12-02)
LIST_MAX_PAGES = 1000           # and 10,000 rows of a list (page 1001 answers HTTP 500)

# The list's range filters work only with both ends (one end alone is
# ignored, 2026-12-02): the end a caller leaves out is sent this wide.
RANGE_FLOOR = -999_999_999_999  # thousands of kronor; answered like the site's own lowest bound
RANGE_CEILING = 999_999_999_999
EMPLOYEES_CEILING = 999_999_999

_SEARCH_LISTS = {"auto": ("companies", "page"), "name": ("companiesByName", "nspage"), "inactive": ("inactiveCompanies", "iapage")}
_SEARCH_SORT_NAMES = {token: name for name, token in refs.SEARCH_SORTS.items()}
_LIST_SORT_NAMES = {token: name for name, token in refs.LIST_SORTS.items()}


def _cached(name, cache_ttl, fn, **params):
    return cached_call(f"allabolag.{name}", params, lambda **kw: fn(**kw), cache_ttl)


# ---- what the site's pages do not show -----------------------------------------------

def _public(value):
    """The answer without what the config switches keep back: `birth_date`
    and `other_figures` keys, at any depth."""
    if isinstance(value, dict):
        return {key: _public(item) for key, item in value.items()
                if not (key == "birth_date" and not config.ALLABOLAG_BIRTH_DATES)
                and not (key == "other_figures" and not config.ALLABOLAG_UNLISTED_FIGURES)}
    if isinstance(value, list):
        return [_public(item) for item in value]
    return value


def _pagination(page, per_page, total_pages, total_count, cap):
    return {"page": page, "items_per_page": per_page, "total_pages": min(total_pages or 0, cap), "total_count": total_count or 0}


# ---- the shared company record -------------------------------------------------------

def _company_record(company):
    return parsers.parse_company(fetch.fetch_company(company))


def _record(company):
    """A company's parsed page record (cached). Unknown -> NotFound."""
    try:
        return _cached("company", ttl.COMPANY_CACHE, _company_record, company=company)
    except AllabolagNotFound:
        raise AllabolagNotFound(f"company {company} not found")


def _identity(record):
    return {"id": record["id"], "org_number": record["org_number"], "name": record["name"], "link": record["link"]}


_DETAILS_LEFT_OUT = ("legal_id", "accounts", "group_accounts", "offices", "annual_report_periods")


# ---- companies/details ---------------------------------------------------------------

def company_details(company):
    """Everything on the company's pages except the yearly accounts
    (companies/financials), the group tree (companies/network), the
    workplaces (companies/offices) and the registry events
    (companies/events)."""
    record = _record(company)
    answer = {key: value for key, value in record.items() if key not in _DETAILS_LEFT_OUT}
    if not config.ALLABOLAG_SHAREHOLDER_NAMES:
        answer["shareholders"] = None
    answer["offices_count"] = len(record["offices"])
    answer["accounts_years"] = [year["year"] for year in record["accounts"]]
    return _public(answer)


# ---- companies/financials ------------------------------------------------------------

def company_financials(company):
    """Up to five years of annual accounts, newest first: the company's
    own, and its group's where it reports as one. Money is in full units
    of `currency`."""
    record = _record(company)
    return _public({
        **_identity(record),
        "currency": record["currency"] or next((year["currency"] for year in record["accounts"] if year["currency"]), None),
        "share_capital": record["share_capital"],
        "estimated_revenue": record["estimated_revenue"],
        "accounts": record["accounts"],
        "accounts_count": len(record["accounts"]),
        "group_accounts": record["group_accounts"],
        "group_accounts_count": len(record["group_accounts"]),
        "annual_report_periods": record["annual_report_periods"],
    })


# ---- companies/network / offices / events --------------------------------------------

def _legal_id(record):
    if not record.get("legal_id"):
        raise AllabolagNotFound(f"company {record.get('id')} has no organisation number on the site")
    return record["legal_id"]


def _group(legal_id):
    try:
        return parsers.parse_group(fetch.fetch_group(legal_id))
    except AllabolagNotFound:
        return None         # the company is in no group


def company_network(company):
    """The company's group: who owns it and what it owns, as a tree from
    the top company down. A company in no group has `tree` null."""
    record = _record(company)
    group = _cached("group", ttl.GROUP_CACHE, _group, legal_id=_legal_id(record))
    summary = record["group"] or {}
    return _public({
        **_identity(record),
        "companies_count": (group or {}).get("companies_count") or summary.get("companies_count"),
        "subsidiaries_count": summary.get("subsidiaries_count"),
        "parent": summary.get("parent"),
        "tree": (group or {}).get("tree"),
        "group_accounts": (group or {}).get("group_accounts") or [],
    })


def _offices(legal_id):
    return parsers.parse_offices(fetch.fetch_offices(legal_id))


def company_offices(company):
    """Every workplace the company has registered, with its address."""
    record = _record(company)
    results = _cached("offices", ttl.OFFICES_CACHE, _offices, legal_id=_legal_id(record))
    return {**_identity(record), "count": len(results), "results": results}


def _events(legal_id):
    raw = fetch.fetch_events(legal_id)
    return {"history_years": parsers.parse_event_years(raw), "results": parsers.parse_events(raw)}


def company_events(company):
    """The company's latest registry events, newest first, each with what
    changed. The site shows a visitor the latest three; `history_years`
    says how far back its (paid) history goes."""
    record = _record(company)
    found = _cached("events", ttl.EVENTS_CACHE, _events, legal_id=_legal_id(record))
    return {**_identity(record), "history_years": found["history_years"], "count": len(found["results"]), "results": found["results"]}


# ---- places --------------------------------------------------------------------------

def _place(resolver, value):
    """A county / municipality a caller typed -> the site's spelling. One
    the site does not have is a NotFound (a 404), like any other record; a
    list that names none or too many stays a ValueError (a 400)."""
    if not value:
        return None
    try:
        return resolver(value)
    except refs.UnknownPlace as e:
        raise AllabolagNotFound(str(e))


# ---- the search page -----------------------------------------------------------------

def _search_page(**params):
    """One search page of the site -> its four lists, parsed."""
    props = fetch.fetch_search({key: value for key, value in params.items() if value not in (None, "")})
    return {
        "companies": parsers.parse_search(props, "companies"),
        "companiesByName": parsers.parse_search(props, "companiesByName"),
        "inactiveCompanies": parsers.parse_search(props, "inactiveCompanies"),
        "people": parsers.parse_people_search(props),
    }


def _search(query, page_param=None, page=1, sort=None, county=None, municipality=None, city=None):
    params = {"q": query, "sort": sort, "county": county, "municipality": municipality, "postplace": city}
    if page_param and page > 1:
        params[page_param] = page
    return cached_call("allabolag.search_page", params, _search_page, ttl.SEARCH_CACHE)


def companies_search(query, search_by="auto", status="active", sort=None, county=None, municipality=None, city=None, page=1):
    """Companies for a name, an organisation number or an industry, as the
    site's own search box answers them."""
    which, page_param = _SEARCH_LISTS["inactive" if status == "inactive" else search_by]
    county, municipality = _place(refs.county, county), _place(refs.municipality, municipality)
    found = _search(query, page_param, page, sort, county, municipality, city)[which]
    return _public({
        "query": query,
        "search_by": search_by,
        "status": status,
        "industry": found["industry"] if which == "companies" else None,
        "sort": _SEARCH_SORT_NAMES.get(sort, "relevance"),
        "results": found["results"],
        "facets": found["facets"],
        "pagination": _pagination(page, SEARCH_PAGE_SIZE, found["total_pages"], found["total_count"], SEARCH_MAX_PAGES),
    })


def people_search(query, page=1):
    """People who hold or held a role in a Swedish company, by name."""
    found = _search(query, "bppage", page)["people"]
    return _public({
        "query": query,
        "results": found["results"],
        "pagination": _pagination(page, PEOPLE_PAGE_SIZE, found["total_pages"], found["total_count"], SEARCH_MAX_PAGES),
    })


# ---- companies/suggestions -----------------------------------------------------------

def _suggestions(query):
    results = parsers.parse_suggestions(fetch.fetch_suggestions(query))
    return {"query": query, "count": len(results), "results": results}


def companies_suggestions(**data):
    return cached_call("allabolag.suggestions", data, _suggestions, ttl.SUGGESTIONS_CACHE)


# ---- industries (shared) -------------------------------------------------------------

def _industries():
    return _cached("industries", ttl.REFERENCE_CACHE, lambda: parsers.parse_industries(fetch.fetch_industries()))


def _industry_filter(value):
    """The `industry` param -> ([{code, name}], the site's comma-joined
    codes). It is one industry by name, or one or more codes."""
    if not value:
        return None, None
    rows = _industries()
    tokens = [part.strip() for part in value.split(",") if part.strip()]
    if tokens and all(token.isdigit() for token in tokens):
        by_code = {row["code"]: row for row in rows}
        unknown = [token for token in tokens if token not in by_code]
        if unknown:
            raise AllabolagNotFound(f"No industry with the code {', '.join(unknown)}: /allabolag/industries/list has them all.")
        found = [by_code[token] for token in dict.fromkeys(tokens)]
    else:
        wanted = " ".join(value.split()).lower()
        found = [row for row in rows if row["name"].lower() == wanted]
        if not found:
            raise AllabolagNotFound(f"No industry named '{value}' on allabolag.se (its names are Swedish: Restauranger, "
                                    "Bilar, Advokatbyråer): /allabolag/industries/list has them all.")
    return found, ",".join(row["code"] for row in found)


# ---- companies/list ------------------------------------------------------------------

def _thousands(value, up):
    """A caller's amount in kronor -> the site's thousands."""
    return (math.ceil if up else math.floor)(value / parsers.THOUSAND)


def _range(low, high, floor, ceiling, money=True):
    """The two ends of a range filter as the site takes them, or (None,
    None) when the caller set neither."""
    if low is None and high is None:
        return None, None
    low = floor if low is None else (_thousands(low, False) if money else low)
    high = ceiling if high is None else (_thousands(high, True) if money else high)
    return low, high


def _list_page(**params):
    return parsers.parse_list(fetch.fetch_segmentation({key: value for key, value in params.items() if value not in (None, "")}))


def companies_list(industry=None, sni_code=None, location=None, postcode=None, company_type=None,
                   revenue_min=None, revenue_max=None, profit_min=None, profit_max=None,
                   employees_min=None, employees_max=None, has_phone=None, has_email=None, has_address=None,
                   sort=None, page=1):
    """Every company that fits a set of filters (the site's "Segmentering"
    list), 10 a page."""
    industries, codes = _industry_filter(industry)
    location = _place(refs.places, location)
    revenue_from, revenue_to = _range(revenue_min, revenue_max, RANGE_FLOOR, RANGE_CEILING)
    profit_from, profit_to = _range(profit_min, profit_max, RANGE_FLOOR, RANGE_CEILING)
    employees_from, employees_to = _range(employees_min, employees_max, 0, EMPLOYEES_CEILING, money=False)
    params = {
        "proffIndustryCode": codes, "naceIndustry": sni_code,
        "location": ",".join(part for part in (location, postcode) if part) or None,
        "companyType": company_type,
        "revenueFrom": revenue_from, "revenueTo": revenue_to,
        "profitFrom": profit_from, "profitTo": profit_to,
        "numEmployeesFrom": employees_from, "numEmployeesTo": employees_to,
        "phone": "true" if has_phone else None, "email": "true" if has_email else None,
        "postalAddress": "true" if has_address else None,
        "sort": sort, "page": page if page > 1 else None,
    }
    found = cached_call("allabolag.list_page", params, _list_page, ttl.LIST_CACHE)
    return _public({
        "industries": industries,
        "sort": _LIST_SORT_NAMES.get(sort, "relevance"),
        "filter_limits": found["filter_limits"],
        "results": found["results"],
        "pagination": _pagination(page, found["items_per_page"] or LIST_PAGE_SIZE, found["total_pages"], found["total_count"], LIST_MAX_PAGES),
    })


# ---- companies/insolvencies, companies/new -------------------------------------------

def _register_page(kind, **params):
    params = {key: value for key, value in params.items() if value not in (None, "")}
    if kind == "liquidations":
        return parsers.parse_register_list(fetch.fetch_liquidations(params), "liquidations")
    return parsers.parse_register_list(fetch.fetch_establishments(params), "establishments")


def _register(kind, industry, location, page):
    industries, codes = _industry_filter(industry)
    location = _place(refs.places, location)
    params = {"kind": kind, "proffIndustryCode": codes, "location": location, "page": page if page > 1 else None}
    found = cached_call("allabolag.register_page", params, _register_page, ttl.REGISTER_CACHE)
    return _public({
        "industries": industries,
        "location": location,
        "results": found["results"],
        "statistics": found["statistics"],
        "pagination": _pagination(page, REGISTER_PAGE_SIZE, found["total_pages"], found["total_count"], LIST_MAX_PAGES),
    })


def companies_insolvencies(industry=None, location=None, page=1):
    """Bankruptcies and liquidations, newest first, with the count of
    each month."""
    return _register("liquidations", industry, location, page)


def companies_new(industry=None, location=None, page=1):
    """Newly registered companies, newest first, with the count of each
    month."""
    return _register("establishments", industry, location, page)


# ---- people/details ------------------------------------------------------------------

def _person(person):
    return parsers.parse_person(fetch.fetch_person(person))


def person_details(person):
    """A person: every role they hold, with the company behind it, and the
    people they share a board with."""
    try:
        return _public(_cached("person", ttl.PERSON_CACHE, _person, person=person))
    except AllabolagNotFound:
        raise AllabolagNotFound(f"person {person} not found")


# ---- industries/list, locations/list -------------------------------------------------

def _sni_codes():
    return _cached("sni_codes", ttl.REFERENCE_CACHE, lambda: parsers.parse_sni_codes(fetch.fetch_sni_codes()))


def industries_list(type="industry"):
    """The values of the `industry` filter (the site's own industries), or
    with type=sni the SNI classification behind `sni_code`."""
    results = _sni_codes() if type == "sni" else _industries()
    return {"type": type, "count": len(results), "results": results}


def _locations():
    return _cached("locations", ttl.REFERENCE_CACHE, lambda: parsers.parse_locations(fetch.fetch_locations()))


def locations_list():
    """Sweden's counties and municipalities as the site names them: the
    values of the `county`, `municipality` and `location` filters."""
    results = _locations()
    return {"count": len(results), "results": results}
