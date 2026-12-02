"""Marshmallow request schemas for every /allabolag/* route.

ONE param per input (never a sibling `url` / `id` pair):

    company   an organisation number (556251-4272 or 5562514272), an
              allabolag.se company id (2JZRZHCI5YH9F) OR an allabolag.se
              company link (any of the company's tabs)
    person    a person id (10546585) OR an allabolag.se person link

Places are the site's own names (refs.COUNTIES / refs.MUNICIPALITIES): the
site matches them letter for letter, so api.py maps a name to its spelling
and answers 404 for a place (or an industry) the site does not have. A
value the site would silently ignore (an unknown sort, a filter the
deregistered list does not take) is a 400.
"""
from marshmallow import ValidationError, fields, validate, validates_schema

from allabolag import refs
from allabolag.api import LIST_MAX_PAGES, SEARCH_MAX_PAGES
from schema_fields import BaseSchema, ChoiceField, PageField, QueryField, RefField, StrippedString, TrueOnlyFlag
from scraper_utils.schema import max_length

MAX_AMOUNT = 10 ** 15          # kronor: far above the largest company on the site, and still an integer the site reads


class CompanyRefField(RefField):
    resolver = staticmethod(refs.resolve_company)


class PersonRefField(RefField):
    resolver = staticmethod(refs.resolve_person)


def _optional(resolver, description):
    """An optional param whose value is put in the form the site takes."""
    return RefField(resolver=resolver, required=False, load_default=None, metadata={"description": description})


def _place(description):
    """A county or municipality by name; api.py finds the site's spelling."""
    return StrippedString(load_default=None, validate=max_length(300), metadata={"description": description})


def _amount(description):
    return fields.Integer(load_default=None, strict=False, validate=validate.Range(min=-MAX_AMOUNT, max=MAX_AMOUNT),
                          metadata={"description": description})


_COMPANY = {"description": "organisation number (556251-4272), allabolag.se company id (2JZRZHCI5YH9F), "
                           "or an allabolag.se company link"}
_INDUSTRY = ("one of the site's industries by its Swedish name (Restauranger) or its code (10006755); several codes "
             "are comma-separated. /allabolag/industries/list has them all")
_LOCATION = ("counties or municipalities, comma-separated (Stockholm or Solna,Uppsala); "
             "/allabolag/locations/list has them all")


class CompaniesSearchSchema(BaseSchema):
    query = QueryField(metadata={
        "description": "company name, organisation number, or one of the site's industries by its Swedish name (Restauranger)"})
    search_by = ChoiceField(["auto", "name"], load_default="auto", metadata={
        "description": "auto (default): as the site's search box, a query that names an industry lists that industry; "
                       "name: company names only"})
    status = ChoiceField(["active", "inactive"], load_default="active", metadata={
        "description": "active (default), or inactive for deregistered companies whose name matches"})
    sort = ChoiceField(refs.SEARCH_SORTS, metadata={
        "description": "relevance (default), revenue_desc, revenue_asc, employees_desc or employees_asc"})
    county = _place("limit to one of Sweden's 21 counties (Stockholm, Skåne, Västra Götaland)")
    municipality = _place("limit to one of Sweden's 290 municipalities (Solna, Göteborg)")
    city = _optional(refs.city, "limit to a postal town (Kista, Västra Frölunda), written as the site writes it")
    page = PageField(max_page=SEARCH_MAX_PAGES, metadata={
        "description": "page of 25 companies; the site serves 400 pages (10,000 companies) per search"})

    @validates_schema
    def _inactive_takes_no_filter(self, data, **kwargs):
        if data.get("status") != "inactive":
            return
        if data.get("search_by") == "name":
            raise ValidationError("status=inactive already matches by name: leave search_by out.", "search_by")
        for name in ("sort", "county", "municipality", "city"):
            if data.get(name):
                raise ValidationError("The site's list of deregistered companies takes no sort and no place filter.", name)


class CompaniesSuggestionsSchema(BaseSchema):
    query = QueryField(metadata={"description": "the first letters of a company name (2 or more)"},
                       validate=validate.Length(min=2, error="Must be at least 2 characters."))


class CompanySchema(BaseSchema):
    company = CompanyRefField(metadata=_COMPANY)


class CompaniesListSchema(BaseSchema):
    industry = StrippedString(load_default=None, validate=max_length(200), metadata={"description": _INDUSTRY})
    sni_code = _optional(refs.sni_code, "SNI industry code of 2 to 5 digits (55, 55.101 or 55101); several are comma-separated")
    location = _place(_LOCATION)
    postcode = _optional(refs.postcode, "a Swedish postcode of the visiting address (111 20 or 11120)")
    company_type = ChoiceField(refs.COMPANY_TYPES, metadata={
        "description": "legal form: limited_company, sole_trader, partnership, other, or one form by its Swedish name "
                       "(Bostadsrättsförening, Kommanditbolag, Ideell förening)"})
    revenue_min = _amount("lowest revenue of the latest accounts, in SEK (1000000)")
    revenue_max = _amount("highest revenue of the latest accounts, in SEK")
    profit_min = _amount("lowest net profit of the latest accounts, in SEK (may be negative)")
    profit_max = _amount("highest net profit of the latest accounts, in SEK")
    employees_min = fields.Integer(load_default=None, strict=False, validate=validate.Range(min=0, max=10 ** 7),
                                   metadata={"description": "fewest employees"})
    employees_max = fields.Integer(load_default=None, strict=False, validate=validate.Range(min=0, max=10 ** 7),
                                   metadata={"description": "most employees"})
    has_phone = TrueOnlyFlag(metadata={"description": "true: only companies with a phone number"})
    has_email = TrueOnlyFlag(metadata={"description": "true: only companies with an email address on the site "
                                                      "(the list itself carries no email; companies/details does)"})
    has_address = TrueOnlyFlag(metadata={"description": "true: only companies with a postal address"})
    sort = ChoiceField(refs.LIST_SORTS, metadata={
        "description": "relevance (default), name_asc, industry, postcode, revenue_desc, revenue_asc, profit_desc, "
                       "profit_asc (net profit), employees_desc, employees_asc, registration_date_desc or registration_date_asc"})
    page = PageField(max_page=LIST_MAX_PAGES, metadata={
        "description": "page of 10 companies; the site serves 1,000 pages (10,000 companies) per set of filters"})

    @validates_schema
    def _ranges_in_order(self, data, **kwargs):
        for low, high in (("revenue_min", "revenue_max"), ("profit_min", "profit_max"), ("employees_min", "employees_max")):
            if data.get(low) is not None and data.get(high) is not None and data[low] > data[high]:
                raise ValidationError(f"Must not be below {low}.", high)


class CompaniesRegisterSchema(BaseSchema):
    industry = StrippedString(load_default=None, validate=max_length(200), metadata={"description": _INDUSTRY})
    location = _place(_LOCATION)
    page = PageField(max_page=LIST_MAX_PAGES, metadata={
        "description": "page of 10 companies, newest first; the site serves 1,000 pages per set of filters"})


class PeopleSearchSchema(BaseSchema):
    query = QueryField(metadata={"description": "a person's name (Anders Svensson)"})
    page = PageField(max_page=SEARCH_MAX_PAGES, metadata={
        "description": "page of 25 people; the site serves 400 pages (10,000 people) per search"})


class PersonSchema(BaseSchema):
    person = PersonRefField(metadata={"description": "person id (10546585), or an allabolag.se person link"})


class IndustriesListSchema(BaseSchema):
    type = ChoiceField(["industry", "sni"], load_default="industry", metadata={
        "description": "industry (default): the site's own industries, the values of `industry`; "
                       "sni: the SNI classification, the values of `sni_code`"})


class LocationsListSchema(BaseSchema):
    pass
