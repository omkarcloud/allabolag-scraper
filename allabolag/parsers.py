"""Raw answers of www.allabolag.se -> clean dicts for every /allabolag/*
endpoint. Pure functions, no I/O.

Fixtures (allabolag/fixtures/, captured 2026-12-02 through fetch.py; each
is the raw answer as the site sent it):
  company_*.json            the company page's data, one per kind of record:
                            a large limited company with group accounts, an
                            advertiser's listing, a limited partnership, a
                            sole trader and the business registered under
                            one, a deregistered partnership (the sparse
                            one), a foreign company's branch, a group
                            parent; the redirect an organisation number is
                            answered with, and the not-found answer
  company_page_*.html.gz    the same data inside the page itself
  search_*.json             the search page's data: an industry, a name, an
                            organisation number, no result, a page past
                            the end, people
  list_*.json               the filter list ("Segmentering")
  insolvencies*.json        bankruptcies and liquidations
  new_companies*.json       newly registered companies
  person_*.json             a person; group_*, offices_*, events_*,
                            suggestions_*, industries, sni_codes, locations:
                            the JSON calls

What every parser does with the site's values:
  * money is published in thousands (39333 = 39.3 million kronor) and is
    returned in full units of its currency;
  * the site calls three figures "profit": a company's record, a row of
    the filter list and a row of the insolvency list carry the year's net
    profit (`net_profit`), a row of the search page the profit after
    financial items (`profit_after_financial_items`). Checked against the
    companies' own accounts on 2026-12-02;
  * dates come as 23.11.1984 or 1984-11-23 and leave as 1984-11-23;
  * numbers arrive as text and leave as numbers; a head count the site
    gives as a band ("1-4", "10000-") is `employees_range`;
  * a sole trader's organisation number is printed as the site prints it
    (821022-XXXX);
  * a person with a protected identity has no name (`name` is null and
    `is_identity_protected` true).
Three values are the caller's to keep or drop (api.py reads the config
switches): `birth_date`, the names in `shareholders` and `other_figures`.
"""
import re

from allabolag import refs
from scraper_utils.dates import day_first_date
from scraper_utils.text import clean, html_to_text
from scraper_utils.values import as_dict, as_list, number

THOUSAND = 1000

_GENDERS = {"M": "male", "F": "female"}
_SNI_RE = re.compile(r"^\s*(\d{2,5})\s+(.+?)\s*$")
_CAMEL_RE = re.compile(r"(?<=[a-z0-9])(?=[A-Z])")
_EVENT_NOISE = ("id", "resourceId")        # the site's row ids inside an event


# ---- values --------------------------------------------------------------------------

def _money(value):
    """A figure the site publishes in thousands -> full units."""
    n = number(value)
    if n is None:
        return None
    full = n * THOUSAND
    return int(round(full)) if abs(full - round(full)) < 1e-6 else full


def _date(value):
    """23.11.1984 / 1984-11-23 -> 1984-11-23."""
    return day_first_date(value) if isinstance(value, str) else None


def _lower(value):
    return value.strip().lower() if isinstance(value, str) and value.strip() else None


def _snake(name):
    return _CAMEL_RE.sub("_", str(name)).lower()


def _headcount(value):
    """(employees, employees_range): '19' -> (19, None); '1-4' -> (None,
    '1-4'); '10000-' -> (None, '10000+')."""
    if value is None:
        return None, None
    n = number(value)
    if n is not None:
        return int(n), None
    text = clean(value)
    if not text:
        return None, None
    return None, (text[:-1] + "+" if text.endswith("-") else text)


def _period(value):
    """(year, 'YYYY-MM' or None) of '2025-12' / '2025'."""
    text = str(value or "").strip()
    year = int(text[:4]) if re.match(r"^\d{4}", text) else None
    return year, (text[:7] if re.match(r"^\d{4}-\d{2}", text) else None)


def _postcode(value):
    text = clean(value)
    if text and re.match(r"^\d{5}$", text):
        return f"{text[:3]} {text[3:]}"
    return text


def parse_address(raw):
    """{street, postcode, city} of an address object, or None when it is
    empty. (The site's `boxAddressLine` was empty in all 9,832 addresses
    saved on 2026-12-02; a box address stands in the street line.)"""
    raw = as_dict(raw)
    address = {
        "street": clean(raw.get("addressLine")) or clean(raw.get("boxAddressLine")),
        "postcode": _postcode(raw.get("zipCode")),
        "city": clean(raw.get("postPlace")),
    }
    return address if any(address.values()) else None


def _coordinates(location):
    """(latitude, longitude) of a location's first point."""
    point = as_dict(next(iter(as_list(as_dict(location).get("coordinates"))), None))
    return number(point.get("ycoordinate")), number(point.get("xcoordinate"))


def _sni(values):
    """['55101 Hotellverksamhet med restaurangrörelse'] -> [{code, name}]."""
    out = []
    for value in as_list(values):
        match = _SNI_RE.match(value) if isinstance(value, str) else None
        if match:
            out.append({"code": match.group(1), "name": match.group(2)})
        elif clean(value):
            out.append({"code": None, "name": clean(value)})
    return out


def _industries(values):
    out = []
    for item in as_list(values):
        item = as_dict(item)
        name = clean(item.get("name"))
        if name:
            out.append({"code": str(item["code"]) if item.get("code") is not None else None, "name": name})
    return out


def _status(raw, remarks=None):
    """(status, description, date) of a status object, the first remark
    standing in for a description the object lacks."""
    raw = as_dict(raw)
    remark = as_dict(next(iter(as_list(remarks)), None))
    return (_lower(raw.get("status")), clean(raw.get("description")) or clean(remark.get("desc")),
            _date(raw.get("statusDate")) or _date(remark.get("date")))


def _remarks(values):
    return [{"description": clean(as_dict(item).get("desc")), "date": _date(as_dict(item).get("date"))}
            for item in as_list(values) if clean(as_dict(item).get("desc"))]


def _certificates(values):
    out = []
    for item in as_list(values):
        item = as_dict(item)
        if item.get("type"):
            level = number(item.get("subType"))
            out.append({"type": _lower(item.get("type")), "level": level if level is not None else clean(item.get("subType")),
                        "start_date": _date(item.get("startDate"))})
    return out


# ---- people --------------------------------------------------------------------------

def _person_name(value):
    """(name, is_identity_protected)."""
    name = clean(value)
    return (None, True) if name == refs.PROTECTED_NAME else (name, False)


def parse_role(raw, group=None):
    """One holder of a role in a company: a person, or a company (an audit
    firm, a partner) whose `id` is its organisation number."""
    raw = as_dict(raw)
    is_company = raw.get("type") == "Company" or (raw.get("companyId") and not raw.get("personId"))
    holder_id = raw.get("id") or raw.get("personId") or raw.get("companyId")
    holder_id = str(holder_id) if holder_id else None
    name, protected = _person_name(raw.get("name"))
    birth_date = None if is_company else _date(raw.get("birthDate"))
    holder = {
        "type": "company" if is_company else "person",
        "id": holder_id,
        "name": name,
        "role": clean(raw.get("role") or raw.get("title")),
        "birth_year": int(birth_date[:4]) if birth_date else None,
        "birth_date": birth_date,
        "is_identity_protected": protected,
        "link": (refs.company_link(holder_id, name) if is_company else refs.person_link(holder_id, name)),
    }
    if group:           # a company's own board is grouped; a list row's people are not
        holder = {**{k: holder[k] for k in ("type", "id", "name", "role")}, "group": refs.ROLE_GROUPS.get(group, _lower(group)),
                  **{k: holder[k] for k in ("birth_year", "birth_date", "is_identity_protected", "link")}}
    return holder


def _roles(raw):
    """Every role of a company's `roles` object, group by group."""
    out = []
    for group in as_list(as_dict(raw).get("roleGroups")):
        group = as_dict(group)
        out += [parse_role(role, group.get("name")) for role in as_list(group.get("roles"))]
    return out


def _row_people(raw):
    """A list row's `personRoles` and `companyRoles` as role holders."""
    return ([parse_role(role) for role in as_list(raw.get("personRoles"))]
            + [parse_role({**as_dict(role), "type": "Company"}) for role in as_list(raw.get("companyRoles"))])


# ---- accounts ------------------------------------------------------------------------

def _figure(value, kind):
    if kind == "money":
        return _money(value)
    n = number(value)
    return int(n) if kind == "count" and n is not None else n


def _year_head(raw):
    year, period = _period(raw.get("period") or raw.get("year"))
    return {
        "year": number(raw.get("year")) if number(raw.get("year")) is not None else year,
        "period": period,
        "period_start": _date(raw.get("periodStart")),
        "period_end": _date(raw.get("periodEnd")),
        "months": number(raw.get("length")),
        "currency": clean(raw.get("currency")),
        "is_combined": bool(raw.get("combined")),
        "remark": _lower(raw.get("remark")),
        "audit_comment": _lower(raw.get("otherAuditComment")) if isinstance(raw.get("otherAuditComment"), str) else None,
    }


def parse_account_year(raw):
    """One year of accounts: the period, then the site's four sections with
    the figures its accounts tab lists, then `other_figures` (what the data
    carries beyond them, as the site writes it: money in thousands)."""
    raw = as_dict(raw)
    amounts = {as_dict(item).get("code"): as_dict(item).get("amount") for item in as_list(raw.get("accounts"))}
    year = _year_head(raw)
    for section, rows in refs.ACCOUNT_SECTIONS:
        year[section] = {key: _figure(amounts.get(code), kind) for code, key, kind in rows}
    year["other_figures"] = [
        {"code": code, "name": refs.UNLISTED_ACCOUNT_LABELS.get(code, code), "value": number(amount)}
        for code, amount in amounts.items() if code and code not in refs.SHOWN_ACCOUNT_CODES and number(amount) is not None]
    return year


_SUMMARY_FIGURES = {code: (key, kind) for _, rows in refs.ACCOUNT_SECTIONS for code, key, kind in rows}


def parse_account_summary(raw, shown, dated=False):
    """One year of the short accounts a role or a group member carries: the
    period and the figures named in `shown` (the ones the site prints
    there); the rest go to `other_figures`. `dated` adds the period's
    first and last day and the remark, where the site gives them (a group
    member's years; a role's years carry neither)."""
    raw = as_dict(raw)
    amounts = {as_dict(item).get("code"): as_dict(item).get("amount") for item in as_list(raw.get("accounts"))}
    head = _year_head(raw)
    year = {"year": head["year"], "period": head["period"]}
    if dated:
        year.update({"period_start": head["period_start"], "period_end": head["period_end"], "remark": head["remark"]})
    year["currency"] = head["currency"]
    for code in shown:
        key, kind = _SUMMARY_FIGURES[code]
        year[key] = _figure(amounts.get(code), kind)
    year["other_figures"] = [
        {"code": code, "name": _SUMMARY_FIGURES.get(code, (refs.UNLISTED_ACCOUNT_LABELS.get(code, code),))[0], "value": number(amount)}
        for code, amount in amounts.items() if code and code not in shown and number(amount) is not None]
    return year


# ---- a company -----------------------------------------------------------------------

def _estimated_revenue(text, year):
    """'20000 - 49999' / '> 10000000' (thousands) -> {min, max, year}."""
    numbers = [int(n) * THOUSAND for n in re.findall(r"\d+", str(text or ""))]
    if not numbers:
        return None
    text = str(text)
    if len(numbers) >= 2:
        low, high = numbers[0], numbers[1]
    elif "<" in text:
        low, high = None, numbers[0]
    else:
        low, high = numbers[0], None
    return {"min": low, "max": high, "year": number(year)}


def _social(raw):
    raw = as_dict(raw)
    social = {
        "linkedin": clean(raw.get("linkedInUrl")),
        "facebook": clean(raw.get("facebookUrl")),
        "instagram": clean(raw.get("instagramUrl")),
        "twitter": clean(raw.get("twitterUrl")),
        "youtube": clean(raw.get("youtubeUrl")),
        "google_plus": clean(raw.get("googlePlusUrl")),
        "trustpilot": clean(raw.get("trustpilotUrl")),
    }
    return social if any(social.values()) else None


def _tax_registrations(company):
    entries = {as_dict(item).get("label"): as_dict(item).get("value") for item in as_list(company.get("registryStatusEntries"))}
    def flag(label):
        value = entries.get(label)
        return value if isinstance(value, bool) else None
    return {
        "is_registered_for_vat": flag("registeredForVat"),
        "is_registered_for_f_tax": flag("registeredForPrepayment"),
        "is_registered_for_payroll_tax": flag("registeredForPayrollTax"),
    }


def _group_summary(raw):
    raw = as_dict(raw)
    if not raw:
        return None
    parent_name = clean(raw.get("parentCompanyName"))
    parent_number = raw.get("parentCompanyOrganisationNumber")
    return {
        "companies_count": number(raw.get("numberOfCompanies")),
        "subsidiaries_count": number(raw.get("numberOfSubsidiaries")),
        "parent": {
            "name": parent_name,
            "org_number": refs.org_number(parent_number),
            "country_code": clean(raw.get("parentCompanyCountryCode")),
            "link": refs.company_link(parent_number, parent_name) if parent_number else None,
        } if parent_name or parent_number else None,
    }


def _trademarks(raw):
    out = []
    for item in as_list(as_dict(raw).get("trademarks")):
        item = as_dict(item)
        registration, application = as_dict(item.get("registration")), as_dict(item.get("application"))
        out.append({
            "title": clean(item.get("title")),
            "type": _lower(item.get("type")),
            "registration_number": clean(registration.get("id")),
            "registration_date": _date(registration.get("date")),
            "expiry_date": _date(registration.get("expiry")),
            "application_number": clean(application.get("id")),
            "application_date": _date(application.get("date")),
            "image": clean(item.get("imageUrl")) or refs.trademark_image_link(item.get("imageId")),
            "case_link": clean(item.get("caseUrl")),
        })
    return out


def _related(raw):
    out = []
    for item in as_list(as_dict(raw).get("companies")):
        item = as_dict(item)
        name = clean(item.get("name"))
        out.append({
            "id": clean(item.get("companyId")),
            "org_number": refs.org_number(item.get("orgnr")),
            "name": name,
            "industry": clean(item.get("industryName")),
            "city": clean(item.get("postPlace")),
            "link": refs.company_link(item.get("companyId"), name, item.get("postPlace"), item.get("industryName")),
        })
    return out


def _main_office(raw):
    raw = as_dict(raw)
    if not raw.get("companyId"):
        return None
    name = clean(raw.get("displayName") or raw.get("name"))
    return {"id": str(raw["companyId"]), "name": name, "link": refs.company_link(raw["companyId"], name)}


def _identity(raw, city=None, industry=None):
    """(id, org number as printed, name, link) of any company object."""
    company_id = raw.get("companyId")
    name = clean(raw.get("name") or raw.get("displayName"))
    return (str(company_id) if company_id else None, refs.org_number(raw.get("orgnr") or raw.get("organisationNumber")),
            name, refs.company_link(company_id, name, city, industry))


def parse_company(props):
    """The company page's data (pageProps) -> the full record every
    /allabolag/companies/* endpoint of one company is cut from. `legal_id`
    is what the site's company/legal calls take: the organisation number
    (a sole trader's code), never returned to a caller."""
    props = as_dict(props)
    c = as_dict(props.get("company"))
    visitor, postal = parse_address(c.get("visitorAddress")), parse_address(c.get("postalAddress"))
    legal_visitor, legal_postal = parse_address(c.get("legalVisitorAddress")), parse_address(c.get("legalPostalAddress"))
    city = (visitor or legal_visitor or postal or {}).get("city")
    main_industry = clean(as_dict(c.get("currentIndustry")).get("name"))
    company_id, org_number, name, link = _identity(c, city, main_industry)
    status, status_description, status_date = _status(c.get("status"), c.get("statusRemarks"))
    employees, employees_range = _headcount(c.get("employees") if c.get("employees") is not None else c.get("numberOfEmployees"))
    accounts_year, accounts_period = _period(c.get("companyAccountsLastUpdatedDate"))
    latitude, longitude = _coordinates(c.get("location"))
    location, domicile = as_dict(c.get("location")), as_dict(c.get("domicile"))
    company_type = as_dict(c.get("companyType"))
    roles = _roles(c.get("roles"))
    shareholders = [{"name": clean(as_dict(item).get("name")), "share_pct": number(as_dict(item).get("share")),
                     "shares": number(as_dict(item).get("numberOfShares")),
                     "id": clean(as_dict(item).get("companyId"))} for item in as_list(c.get("shareholders"))]
    trademarks = _trademarks(props.get("trademarks"))
    slides = [refs.logo_link(as_dict(item).get("imageId")) for item in as_list(c.get("slideShow")) if as_dict(item).get("imageId")]
    return {
        "id": company_id,
        "org_number": org_number,
        "name": name,
        "legal_name": clean(c.get("legalName")),
        "link": link,
        "legal_id": str(c["orgnr"]) if c.get("orgnr") else None,
        "status": status,
        "status_description": status_description,
        "status_date": status_date,
        "status_remarks": _remarks(c.get("statusRemarks")),
        "company_type": clean(company_type.get("name") or company_type.get("code")),
        "company_type_group": refs.COMPANY_TYPE_GROUP_NAMES.get(company_type.get("parentCode")),
        "unit_type": _lower(c.get("businessUnitType")),
        "unit_id": clean(c.get("businessUnitId")),
        "main_office": _main_office(c.get("mainOffice")),
        "registration_date": _date(c.get("registrationDate")),
        "foundation_date": _date(c.get("foundationDate")),
        "foundation_year": number(c.get("foundationYear")),
        "purpose": clean(c.get("purpose")),
        "description": html_to_text(c.get("description")) if c.get("description") else None,
        "tagline": clean(c.get("tagLine")),
        "keywords": [clean(k) for k in as_list(c.get("keywords")) if clean(k)],
        "alternative_names": [{"name": clean(as_dict(item).get("name")), "description": clean(as_dict(item).get("description"))}
                              for item in as_list(c.get("alternativeNames")) if clean(as_dict(item).get("name"))],
        "main_industry": main_industry,
        "industries": _industries(c.get("industries")),
        "sni_codes": _sni(c.get("naceIndustries")),
        "phone": clean(c.get("phone")),
        "phone_2": clean(c.get("phone2")),
        "mobile": clean(c.get("mobile")),
        "mobile_2": clean(c.get("mobile2")),
        "fax": clean(c.get("faxNumber")),
        "legal_phone": clean(c.get("legalPhone")),
        "legal_mobile": clean(c.get("legalMobilePhone")),
        "email": clean(c.get("email")),
        "website": clean(c.get("homePage")),
        "webshop": clean(c.get("webshopUrl")),
        "contact_form": clean(c.get("contactFormUrl")),
        "social": _social(c.get("socialMediaLinks")),
        "external_links": [{"link": clean(as_dict(item).get("url")), "description": clean(as_dict(item).get("description"))}
                           for item in as_list(c.get("externalLinks")) if clean(as_dict(item).get("url"))],
        "contact_persons": [{"name": clean(as_dict(item).get("name")), "role": clean(as_dict(item).get("role")),
                             "phone": clean(as_dict(item).get("telephoneNumber")), "email": clean(as_dict(item).get("email"))}
                            for item in as_list(c.get("contactPersons"))],
        "address": visitor,
        "postal_address": postal,
        "legal_address": legal_visitor,
        "legal_postal_address": legal_postal,
        "county": clean(location.get("county")),
        "municipality": clean(location.get("municipality")),
        "latitude": latitude,
        "longitude": longitude,
        "domicile": {"county": clean(domicile.get("county")), "municipality": clean(domicile.get("municipality"))} if domicile else None,
        **_tax_registrations(c),
        "currency": clean(c.get("currency")),
        "revenue": _money(c.get("revenue")),
        "net_profit": _money(c.get("profit")),
        "accounts_year": accounts_year,
        "accounts_period": accounts_period,
        "employees": employees,
        "employees_range": employees_range,
        "estimated_revenue": _estimated_revenue(c.get("estimatedTurnover"), c.get("turnoverYear")),
        "share_capital": _money(c.get("shareCapital")),
        "is_gazelle": bool(c.get("gaselle")),
        "has_marketing_protection": bool(c.get("marketingProtection")),
        "certificates": _certificates(c.get("certificates")),
        "contact_person": parse_role(c["contactPerson"]) if c.get("contactPerson") else None,
        "roles": roles,
        "roles_count": number(as_dict(c.get("roles")).get("numberOfRoles")),
        "signatory_rules": [clean(line) for line in as_list(c.get("signatories")) if clean(line)],
        "procuration": [clean(line) for line in as_list(c.get("procuration")) if clean(line)],
        "shareholders": shareholders,
        "shareholders_count": number(c.get("totalShareholders")),
        "shareholders_updated": _date(c.get("shareholdersLastUpdatedDate")),
        "group": _group_summary(c.get("corporateStructure")),
        "offices": [{"id": clean(as_dict(item).get("companyId")), "name": clean(as_dict(item).get("name"))}
                    for item in as_list(c.get("businessUnits"))],
        "announcements": [{"date": _date(as_dict(item).get("date")), "type": _lower(as_dict(item).get("type")),
                           "text": clean(as_dict(item).get("text"))} for item in as_list(c.get("announcements"))],
        "trademarks": trademarks,
        "trademarks_count": number(as_dict(props.get("trademarks")).get("hits")),
        "vehicles_count": number(as_dict(c.get("vehicles")).get("numberOfVehicles")),
        "annual_report_periods": [clean(as_dict(item).get("period")) for item in as_list(c.get("annualReports"))
                                  if clean(as_dict(item).get("period"))],
        "logo": refs.logo_link(as_dict(c.get("logo")).get("imageId")),
        "cover_image": refs.logo_link(as_dict(c.get("coverImage")).get("imageId")),
        "images": slides,
        "related_companies": _related(props.get("relatedCompanies")),
        "accounts": [parse_account_year(year) for year in as_list(c.get("companyAccounts"))],
        "group_accounts": [parse_account_year(year) for year in as_list(c.get("corporateAccounts"))],
    }


# ---- list rows -----------------------------------------------------------------------

def _row_core(raw):
    """What every list row has, whichever list it came from."""
    raw = as_dict(raw)
    visitor, postal = parse_address(raw.get("visitorAddress")), parse_address(raw.get("postalAddress"))
    industries = _industries(raw.get("industries") or raw.get("proffIndustries"))
    main_industry = clean(as_dict(raw.get("currentIndustry")).get("name")) or (industries[0]["name"] if industries else None)
    company_id, org_number, name, link = _identity(raw, (visitor or postal or {}).get("city"), main_industry)
    status, status_description, status_date = _status(raw.get("status"), raw.get("statusRemarks"))
    employees, employees_range = _headcount(raw.get("employees") if raw.get("employees") is not None else raw.get("numberOfEmployees"))
    accounts_year, accounts_period = _period(raw.get("companyAccountsLastUpdatedDate"))
    latitude, longitude = _coordinates(raw.get("location"))
    location = as_dict(raw.get("location"))
    return {
        "id": company_id, "org_number": org_number, "name": name, "link": link,
        "status": status, "status_description": status_description, "status_date": status_date,
        "unit_type": _lower(raw.get("businessUnitType")),
        "address": visitor, "postal_address": postal,
        "county": clean(location.get("county")), "municipality": clean(location.get("municipality")),
        "latitude": latitude, "longitude": longitude,
        "main_industry": main_industry, "industries": industries,
        "revenue": _money(raw.get("revenue")), "profit": _money(raw.get("profit")), "currency": clean(raw.get("currency")),
        "accounts_year": accounts_year, "accounts_period": accounts_period,
        "employees": employees, "employees_range": employees_range,
        "has_marketing_protection": bool(raw.get("marketingProtection")),
        "main_office": _main_office(raw.get("mainOffice")),
    }


def _register_fields(raw):
    """What a register row adds (a deregistered company in a search, an
    insolvency, a new company): legal form, dates, the insolvency, the
    tax registrations."""
    company_type = as_dict(raw.get("companyType"))
    insolvency = as_dict(raw.get("bankruptcyLiquidationStatus"))
    said = clean(raw.get("registeredForVatDescription")) or ""
    return {
        "company_type": clean(company_type.get("name") or company_type.get("code")),
        "company_type_group": refs.COMPANY_TYPE_GROUP_NAMES.get(company_type.get("parentCode")),
        "registration_date": _date(raw.get("registrationDate")),
        "foundation_date": _date(raw.get("foundationDate") or raw.get("establishedDate")),
        "insolvency": {"status": clean(insolvency.get("desc")), "code": _lower(insolvency.get("code")),
                       "date": _date(insolvency.get("date"))} if insolvency else None,
        "sni_codes": _sni(raw.get("naceIndustries") or raw.get("naceCategories")),
        "is_registered_for_f_tax": True if said.startswith("Ja") else False if said.startswith("Nej") else None,
        "is_registered_for_payroll_tax": raw.get("registeredForPayrollTax") if isinstance(raw.get("registeredForPayrollTax"), bool) else None,
    }


def parse_search_row(raw, listed="active"):
    """One company of a search: a listed company (contacts, description,
    contact person, logo) or a deregistered one (legal form, dates, the
    insolvency). One shape for both; what a kind does not have is null.
    The site splits a search into active and deregistered companies and
    writes a status only on the second kind: `listed` names the list.
    The two kinds carry a different profit too (checked against the
    companies' own accounts, 2026-12-02): an active row the profit after
    financial items, a deregistered one the year's net profit."""
    raw = as_dict(raw)
    core = _row_core(raw)
    register = _register_fields(raw)
    return {
        "id": core["id"], "org_number": core["org_number"], "name": core["name"],
        "legal_name": clean(raw.get("legalName")), "link": core["link"],
        "status": core["status"] or listed, "status_description": core["status_description"], "status_date": core["status_date"],
        "insolvency": register["insolvency"],
        "company_type": register["company_type"],
        "registration_date": register["registration_date"],
        "unit_type": core["unit_type"],
        "phone": clean(raw.get("phone")), "phone_2": clean(raw.get("phone2")),
        "mobile": clean(raw.get("mobile")), "mobile_2": clean(raw.get("mobile2")),
        "email": clean(raw.get("email")), "website": clean(raw.get("homePage")),
        "address": core["address"], "postal_address": core["postal_address"],
        "county": core["county"], "municipality": core["municipality"],
        "latitude": core["latitude"], "longitude": core["longitude"],
        "main_industry": core["main_industry"], "industries": core["industries"],
        "sni_codes": register["sni_codes"],
        "description": html_to_text(raw.get("description")) if raw.get("description") else None,
        "revenue": core["revenue"],
        "profit_after_financial_items": core["profit"] if listed == "active" else None,
        "net_profit": core["profit"] if listed != "active" else None,
        "currency": core["currency"],
        "accounts_year": core["accounts_year"], "accounts_period": core["accounts_period"],
        "employees": core["employees"], "employees_range": core["employees_range"],
        "contact_person": parse_role(raw["contactPerson"]) if raw.get("contactPerson") else None,
        "certificates": _certificates(raw.get("certificates")),
        "logo": refs.logo_link(as_dict(raw.get("logo")).get("imageId")),
        "has_marketing_protection": core["has_marketing_protection"],
        "main_office": core["main_office"],
    }


def parse_register_row(raw, new=False):
    """One row of the insolvency list or (new=True) of the new-company
    list. A new company has no accounts, phone or insolvency: those keys
    are left out of its row."""
    raw = as_dict(raw)
    core = _row_core(raw)
    register = _register_fields(raw)
    row = {
        "id": core["id"], "org_number": core["org_number"], "name": core["name"], "link": core["link"],
        "status": core["status"], "status_description": core["status_description"], "status_date": core["status_date"],
        "insolvency": register["insolvency"],
        "company_type": register["company_type"], "company_type_group": register["company_type_group"],
        "unit_type": core["unit_type"],
        "registration_date": register["registration_date"], "foundation_date": register["foundation_date"],
        "phone": clean(raw.get("phone")),
        "address": core["address"], "postal_address": core["postal_address"],
        "county": core["county"], "municipality": core["municipality"],
        "latitude": core["latitude"], "longitude": core["longitude"],
        "industries": core["industries"], "sni_codes": register["sni_codes"],
        "revenue": core["revenue"], "net_profit": core["profit"], "currency": core["currency"],
        "accounts_year": core["accounts_year"],
        "employees": core["employees"], "employees_range": core["employees_range"],
        "people": _row_people(raw),
        "is_registered_for_f_tax": register["is_registered_for_f_tax"],
        "is_registered_for_payroll_tax": register["is_registered_for_payroll_tax"],
        "has_marketing_protection": core["has_marketing_protection"],
        "main_office": core["main_office"],
    }
    if new:
        for key in ("insolvency", "phone", "revenue", "net_profit", "currency", "accounts_year"):
            row.pop(key)
    return row


def parse_list_row(raw):
    """One row of the filter list ("Segmentering")."""
    raw = as_dict(raw)
    core = _row_core(raw)
    phones = as_dict(raw.get("phoneNumbers"))
    return {
        "id": core["id"], "org_number": core["org_number"], "name": core["name"], "link": core["link"],
        "status": core["status"], "status_description": core["status_description"], "status_date": core["status_date"],
        "unit_type": core["unit_type"],
        "foundation_date": _date(raw.get("foundationDate")),
        "phone": clean(phones.get("telephoneNumber")) or clean(phones.get("mobilePhone")),
        "address": core["address"], "postal_address": core["postal_address"],
        "county": core["county"], "municipality": core["municipality"],
        "latitude": core["latitude"], "longitude": core["longitude"],
        "industries": core["industries"], "sni_codes": _sni(raw.get("naceCategories")),
        "revenue": core["revenue"], "net_profit": core["profit"], "currency": core["currency"],
        "accounts_year": core["accounts_year"],
        "employees": core["employees"], "employees_range": core["employees_range"],
        "people": _row_people(raw),
        "has_marketing_protection": core["has_marketing_protection"],
        "main_office": core["main_office"],
    }


# ---- the search page -----------------------------------------------------------------

_FACETS = (("navindustrynames", "industries"), ("county", "counties"), ("municipality", "municipalities"), ("postplace", "cities"))


def _facets(filters):
    """The refinements a result list offers, each value with its count."""
    by_type = {as_dict(item).get("filterType"): as_list(as_dict(item).get("filters")) for item in as_list(filters)}
    return {key: [{"name": clean(as_dict(value).get("displayName")), "count": number(as_dict(value).get("hits"))}
                  for value in by_type.get(kind, []) if clean(as_dict(value).get("displayName"))]
            for kind, key in _FACETS}


def parse_search(props, which):
    """The search page's data -> one of its company lists: `which` is
    "companies" (what the site's search box answers: an industry's
    companies when the query names one, else names and organisation
    numbers), "companiesByName" or "inactiveCompanies"."""
    store = as_dict(as_dict(as_dict(props).get("hydrationData")).get("searchStore"))
    box = as_dict(store.get(which))
    industry = as_dict(store.get("proffIndustry"))
    return {
        "industry": {"code": str(industry["code"]), "name": clean(industry.get("name"))} if industry.get("code") else None,
        "total_count": number(box.get("hits")) or 0,
        "total_pages": number(box.get("pages")) or 0,
        "page": number(box.get("currentPage")) or 1,
        "results": [parse_search_row(row, "inactive" if which == "inactiveCompanies" else "active")
                    for row in as_list(box.get("companies"))],
        "facets": _facets(box.get("filters")),
    }


def parse_person_row(raw):
    raw = as_dict(raw)
    name, protected = _person_name(raw.get("name"))
    person_id = str(raw["personId"]) if raw.get("personId") else None
    birth_date = _date(raw.get("birthDate"))
    return {
        "id": person_id,
        "name": name,
        "link": refs.person_link(person_id, name),
        "gender": _GENDERS.get(raw.get("gender")),
        "birth_year": number(raw.get("yearOfBirth")) or (int(birth_date[:4]) if birth_date else None),
        "birth_date": birth_date,
        "age": number(raw.get("age")),
        "roles_count": number(raw.get("numberOfRoles")),
        "is_identity_protected": protected,
    }


def parse_people_search(props):
    """The search page's data -> its list of people."""
    box = as_dict(as_dict(props).get("rolePersons"))
    return {
        "total_count": number(box.get("hits")) or 0,
        "total_pages": number(box.get("pages")) or 0,
        "page": number(box.get("currentPage")) or 1,
        "results": [parse_person_row(row) for row in as_list(box.get("businessPersons"))],
    }


# ---- the list pages ------------------------------------------------------------------

def _filter_limits(raw):
    """The lowest and highest value the list's range filters reach (the
    smallest and largest company on the site), money in full units."""
    raw = as_dict(raw)
    def ends(key, convert):
        box = as_dict(raw.get(key))
        return {"min": convert(box.get("min")), "max": convert(box.get("max"))} if box else None
    return {"revenue": ends("revenue", _money), "profit": ends("profit", _money), "employees": ends("employees", number)}


def parse_list(props):
    """The filter list's data -> its rows and count."""
    props = as_dict(props)
    pagination = as_dict(props.get("pagination"))
    return {
        "total_count": number(props.get("numberOfHits")) or 0,
        "total_pages": number(pagination.get("numberOfAvailablePages")) or 0,
        "page": number(pagination.get("currentPage")) or 1,
        "items_per_page": number(pagination.get("pageSize")) or 10,
        "results": [parse_list_row(row) for row in as_list(props.get("companies"))],
        "filter_limits": _filter_limits(props.get("limits")),
    }


def parse_register_list(props, key):
    """The insolvency list ("liquidations") or the new-company list
    ("establishments") -> rows, count and the page's monthly counts."""
    props = as_dict(props)
    box = as_dict(props.get(key))
    return {
        "total_count": number(box.get("hits")) or 0,
        "total_pages": number(box.get("pages")) or 0,
        "page": number(box.get("currentPage")) or 1,
        "results": [parse_register_row(row, new=(key == "establishments")) for row in as_list(box.get("companies"))],
        "statistics": {"monthly_counts": [{"month": clean(as_dict(item).get("date")), "count": number(as_dict(item).get("value"))}
                                          for item in as_list(as_dict(props.get("histogram")).get("items"))]},
    }


# ---- a person ------------------------------------------------------------------------

def parse_person(raw):
    """A person in full: the profile, every role with its company, the
    people they share a board with, and the industries they work in."""
    raw = as_dict(raw)
    person = parse_person_row(raw)
    roles = []
    for role in as_list(raw.get("roles")):
        role = as_dict(role)
        name = clean(role.get("name"))
        status, status_description, status_date = _status(role.get("status"), role.get("statusRemarks"))
        employees, employees_range = _headcount(role.get("companyNumberOfEmployees"))
        roles.append({
            "role": clean(role.get("role")),
            "company": {
                "org_number": refs.org_number(role.get("id")),
                "name": name,
                "link": refs.company_link(role.get("id"), name),
                "status": status, "status_description": status_description, "status_date": status_date,
                "employees": employees, "employees_range": employees_range,
            },
            "accounts": [parse_account_summary(year, ("SDI", "TR")) for year in as_list(role.get("companyAccounts"))],
        })
    connections = []
    for item in as_list(raw.get("connections")):
        item = as_dict(item)
        name, protected = _person_name(item.get("name"))
        connections.append({
            "id": str(item["personId"]) if item.get("personId") else None,
            "name": name,
            "link": refs.person_link(item.get("personId"), name),
            "gender": _GENDERS.get(item.get("gender")),
            "shared_companies_count": number(item.get("numberOfConnections")),
            "is_identity_protected": protected,
        })
    return {
        **person,
        "roles": roles,
        "connections": connections,
        "connections_count": len(connections),
        "industries": [{"code": str(as_dict(item)["industryCode"]) if as_dict(item).get("industryCode") is not None else None,
                        "name": clean(as_dict(item).get("name"))} for item in as_list(raw.get("industryConnections"))],
    }


# ---- the JSON calls ------------------------------------------------------------------

def _group_node(raw):
    raw = as_dict(raw)
    name = clean(raw.get("name"))
    number_ = raw.get("organisationNumber")
    employees, employees_range = _headcount(raw.get("employees"))
    return {
        "name": name,
        "org_number": refs.org_number(number_),
        "link": refs.company_link(number_, name) if number_ else None,
        "country_code": clean(raw.get("countryCode")),
        "owned_pct": number(raw.get("ownedPercentage")),
        "employees": employees,
        "employees_range": employees_range,
        "is_inactive": bool(raw.get("inactive")),
        "inactive_date": _date(raw.get("inactiveDate")),
        "source_date": _date(raw.get("sourceDate")),
        # The site's tree is set up to show revenue and profit after financial
        # items; a member's years carry no such profit (2026-12-02: SDI and
        # eleven other codes), so revenue is the figure returned.
        "accounts": [parse_account_summary(year, ("SDI",), dated=True) for year in as_list(raw.get("companyAccounts"))],
        "subsidiaries": [_group_node(child) for child in as_list(raw.get("sub"))],
    }


def _count_nodes(node):
    return 1 + sum(_count_nodes(child) for child in node["subsidiaries"])


def parse_group(raw):
    """The group tree, from its top company down, and the group's own
    accounts where the site has them."""
    raw = as_dict(raw)
    tree = _group_node(raw.get("tree"))
    return {
        "companies_count": _count_nodes(tree),
        "tree": tree,
        "group_accounts": [parse_account_summary(year, ("SDI", "resultat_e_finansnetto", "DR"), dated=True)
                           for year in as_list(raw.get("corporateAccounts"))],
    }


def parse_offices(raw):
    """Every workplace of a company. `id` is the workplace's CFAR number."""
    out = []
    for item in as_list(as_dict(raw).get("companies")):
        item = as_dict(item)
        status, status_description, status_date = _status(item.get("status"))
        latitude, longitude = _coordinates(item.get("location"))
        location = as_dict(item.get("location"))
        out.append({
            "id": clean(item.get("businessUnitId") or item.get("companyId")),
            "name": clean(item.get("name")),
            "type": _lower(item.get("businessUnitType")),
            "is_headquarters": bool(item.get("headquarters")),
            "status": status, "status_description": status_description, "status_date": status_date,
            "address": parse_address(item.get("visitorAddress")),
            "postal_address": parse_address(item.get("postalAddress")),
            "county": clean(location.get("county")), "municipality": clean(location.get("municipality")),
            "latitude": latitude, "longitude": longitude,
        })
    return out


def _event_key(key, value):
    """snake_case; a yes/no value reads as a question (publicCompany ->
    is_public_company)."""
    name = _snake(key)
    return f"is_{name}" if isinstance(value, bool) and not name.startswith(("is_", "has_")) else name


def _event_details(value):
    """An event's details with snake_case keys and the site's row ids
    dropped; texts trimmed, everything else as the site wrote it. An
    industry the site names by its code alone ("detailedGroup": "46810")
    gets the {code, description} shape the others have."""
    if isinstance(value, dict):
        out = {}
        for key, item in value.items():
            if key in _EVENT_NOISE:
                continue
            if key == "detailedGroup" and isinstance(item, str):
                item = {"code": item, "description": None}
            out[_event_key(key, item)] = _event_details(item)
        return out
    if isinstance(value, list):
        return [_event_details(item) for item in value]
    if isinstance(value, str):
        return value.strip() or None
    return value


def parse_event_years(raw):
    """The years the site holds events for ("(2016-2026)" -> {from, to});
    a visitor is shown the latest events only."""
    years = re.findall(r"\d{4}", str(as_dict(raw).get("availableYears") or ""))
    return {"from": int(years[0]), "to": int(years[-1])} if years else None


def parse_events(raw):
    """A company's latest registry events (the site gives a visitor 3)."""
    out = []
    for item in as_list(as_dict(raw).get("events")):
        item = as_dict(item)
        out.append({
            "date": _date(item.get("date")),
            "type": _lower(item.get("code")),
            "description": clean(item.get("description")),
            "source": clean(item.get("source")),
            "change": _lower(item.get("changeType")),
            "details": _event_details(item.get("details")) if item.get("details") is not None else None,
        })
    return out


def parse_suggestions(raw):
    out = []
    for item in as_list(raw):
        item = as_dict(item)
        address = parse_address(item.get("visitorAddress"))
        company_id, _, name, link = _identity(item, (address or {}).get("city"))
        out.append({
            "id": company_id,
            "org_number": refs.org_number(item.get("organisationNumber")),
            "name": name,
            "link": link,
            "address": address,
            "has_accounts": item.get("hasAccounting") if isinstance(item.get("hasAccounting"), bool) else None,
        })
    return out


def parse_industries(raw):
    """The site's own industries: [{code, name}]."""
    return [{"code": str(as_dict(item)["code"]), "name": clean(as_dict(item).get("name"))}
            for item in as_list(raw) if as_dict(item).get("code") is not None and clean(as_dict(item).get("name"))]


def parse_sni_codes(raw):
    """The SNI classification: [{code, name, parent_code, parent_name}]."""
    return [{"code": clean(as_dict(item).get("id")), "name": clean(as_dict(item).get("text") or as_dict(item).get("name")),
             "parent_code": clean(as_dict(item).get("groupId")), "parent_name": clean(as_dict(item).get("groupText"))}
            for item in as_list(raw) if clean(as_dict(item).get("id"))]


def parse_locations(raw):
    """The place tree -> a flat list: every county, each followed by its
    municipalities."""
    out = []
    for county in as_list(as_dict(raw).get("children")):
        county = as_dict(county)
        name = clean(county.get("name"))
        if not name:
            continue
        out.append({"name": name, "type": "county", "county": name})
        out += [{"name": clean(as_dict(item).get("name")), "type": "municipality", "county": name}
                for item in as_list(county.get("children")) if clean(as_dict(item).get("name"))]
    return out
