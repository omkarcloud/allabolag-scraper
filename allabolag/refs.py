"""Reference resolvers, link builders and the value tables for /allabolag/*.

ONE param per input: `company` accepts an organisation number, the site's
own company id or any allabolag.se company link; `person` a person id or a
person link. Resolvers raise ValueError with a user-facing message (RefField
turns it into a 400).

Identifier shapes (seen 2026-12-02):
  * organisation number   10 digits, written 556251-4272 or 5562514272
  * company id            8-16 capitals and digits (2JZRZHCI5YH9F,
                          T3P8JGM26I5YIK9, 2B18QV7I0000), sometimes with a
                          "-1" tail. A deregistered company has no id of
                          its own: its organisation number stands in.
  * sole trader           the site keeps a 14-digit code where a company
                          has its organisation number (82102215784110: the
                          owner's birth date, then digits of the site's
                          own). Its pages print it as 821022-XXXX, and so
                          does every answer here; the code itself is only
                          the record's id in the links the site writes.
  * person id             5-12 digits (10546585)

The county and municipality names are the site's own (/api/locations, 21
counties and 290 municipalities, captured 2026-12-02). The site matches
them exactly, capitals included: "stockholm" finds nothing, so every place
a caller types is mapped to the site's spelling here, or refused.
"""
import re
from urllib.parse import quote, unquote, urlparse

SITE = "https://www.allabolag.se"

ORG_NUMBER_RE = re.compile(r"^\d{6}-?\d{4}$")
SITE_ID_RE = re.compile(r"^[0-9A-Z]{8,16}(?:-\d{1,2})?$")
SOLE_TRADER_CODE_RE = re.compile(r"^\d{14}$")
PERSON_ID_RE = re.compile(r"^\d{5,12}$")

# The first path segment of a company's pages (its eight tabs), and of a person's.
COMPANY_PAGES = ("foretag", "bokslut", "nyckeltal", "befattningshavare", "organisation", "händelser",
                 "varumärken", "rapporter", "company")
PERSON_PAGES = ("befattning", "befattningshavare", "nätverksök", "connections", "kontakt", "role")


def _link_segments(value):
    """The path segments of an allabolag.se link (percent-decoded), or None
    when the value is not a link. Raises ValueError for another site."""
    text = value.strip()
    if text.startswith("//"):
        text = "https:" + text
    if not re.match(r"^https?://", text, re.I):
        if not re.match(r"^(www\.)?allabolag\.se(/|$)", text, re.I):
            return None
        text = "https://" + text
    host = (urlparse(text).hostname or "").lower()
    if host != "allabolag.se" and not host.endswith(".allabolag.se"):
        raise ValueError("Must be an allabolag.se link.")
    return [unquote(part) for part in urlparse(text).path.split("/") if part]


def _company_id(value):
    """An organisation number (dash dropped) or a company id, else None."""
    text = (value or "").strip()
    if ORG_NUMBER_RE.match(text):
        return text.replace("-", "")
    text = text.upper()
    return text if SITE_ID_RE.match(text) and any(ch.isdigit() for ch in text) else None      # every id carries a digit: "branscher" is a page, not an id


def resolve_company(value):
    """An organisation number (556251-4272 or 5562514272), a company id
    (2JZRZHCI5YH9F) or an allabolag.se company link -> the id the site's
    company route takes (the organisation number without its dash, or the
    company id)."""
    value = (value or "").strip()
    segments = _link_segments(value)
    if segments is None:
        found = _company_id(value)
        if found:
            return found
        raise ValueError("Must be an organisation number (556251-4272), an allabolag.se company id "
                         "(2JZRZHCI5YH9F) or an allabolag.se company link.")
    found = None
    if len(segments) == 1:                                      # https://www.allabolag.se/5562514272
        found = _company_id(segments[0])
    elif segments[0].lower() in COMPANY_PAGES and len(segments) in (2, 5):
        found = _company_id(segments[-1])
    if not found:
        raise ValueError("Must be an allabolag.se company link "
                         "(https://www.allabolag.se/foretag/<name>/<place>/<industry>/<id>).")
    return found


def resolve_person(value):
    """A person id (10546585) or an allabolag.se person link -> the id."""
    value = (value or "").strip()
    segments = _link_segments(value)
    if segments is None:
        if PERSON_ID_RE.match(value):
            return value
        raise ValueError("Must be a person id (10546585) or an allabolag.se person link.")
    if len(segments) in (2, 4) and segments[0].lower() in PERSON_PAGES and PERSON_ID_RE.match(segments[-1]):
        return segments[-1]
    raise ValueError("Must be an allabolag.se person link (https://www.allabolag.se/befattning/<name>/-/<id>).")


# ---- what the site prints ------------------------------------------------------------

def org_number(value):
    """The organisation number as the site's pages print it: 5562514272 ->
    '556251-4272'. A sole trader's 14-digit code -> '821022-XXXX' (the
    pages show the birth date and hide the rest). Anything else -> None."""
    text = str(value or "").strip().replace("-", "")
    if SOLE_TRADER_CODE_RE.match(text):
        return f"{text[:6]}-XXXX"
    if re.match(r"^\d{10}$", text):
        return f"{text[:6]}-{text[6:]}"
    return None


def _slug(text):
    """A name as the site writes it in a link: lower case, every run of
    other characters one dash; '-' when nothing is left."""
    slug = re.sub(r"[^\w]+", "-", str(text or "").lower(), flags=re.UNICODE).strip("-_")
    return quote(slug) if slug else "-"


def company_link(company_id, name=None, city=None, industry=None):
    """The company's page. The site reads only the id at the end; the
    words before it are written the way its own links write them."""
    if not company_id:
        return None
    return f"{SITE}/foretag/{_slug(name)}/{_slug(city)}/{_slug(industry)}/{quote(str(company_id))}"


def person_link(person_id, name=None):
    if not person_id:
        return None
    return f"{SITE}/befattning/{_slug(name)}/-/{quote(str(person_id))}"


def path_id(path):
    """The id at the end of a site path (/foretag/<name>/<place>/<industry>/<id>)."""
    parts = [part for part in str(path or "").split("?")[0].split("/") if part]
    return unquote(parts[-1]) if parts else None


def logo_link(image_id):
    """A listing's picture (logo, slide show) at its original size."""
    return f"{SITE}/imagine/cache/{image_id}_original.jpg" if image_id else None


def trademark_image_link(image_id):
    return f"{SITE}/images/trademark/{image_id}" if image_id else None


# ---- sorts ---------------------------------------------------------------------------

# companies/search: the five orders of the site's search page (2026-12-02).
SEARCH_SORTS = {
    "relevance": None,
    "revenue_desc": "revenueDesc",
    "revenue_asc": "revenueAsc",
    "employees_desc": "numEmployeesDesc",
    "employees_asc": "numEmployeesAsc",
}

# companies/list: the twelve orders of the site's segmentation page.
LIST_SORTS = {
    "relevance": None,
    "name_asc": "companyNameAsc",
    "industry": "naceIndustryName",
    "postcode": "postNumber",
    "revenue_desc": "revenueDesc",
    "revenue_asc": "revenueAsc",
    "profit_desc": "profitDesc",
    "profit_asc": "profitAsc",
    "employees_desc": "numEmployeesDesc",
    "employees_asc": "numEmployeesAsc",
    "registration_date_desc": "registrationDateDesc",
    "registration_date_asc": "registrationDateAsc",
}

# ---- legal forms ---------------------------------------------------------------------

# The four groups of the site's "Välj bolagsform" filter, and what a
# company's `parentCode` is called in an answer.
COMPANY_TYPE_GROUPS = {
    "limited_company": "AB",
    "sole_trader": "EF",
    "partnership": "HB/KB",
    "other": "OVR",
}
COMPANY_TYPE_GROUP_NAMES = {token: name for name, token in COMPANY_TYPE_GROUPS.items()}

# The single legal forms inside those groups (/api/businessCategories,
# 2026-12-02): the filter takes one by its Swedish name.
COMPANY_TYPE_NAMES = (
    "Allmänna försäkringskassor", "Arbetslöshetskassa", "Bankaktiebolag", "Bostadsförening",
    "Bostadsrättsförening", "Ekonomisk förening", "Enkelt bolag", "Europabolag", "Europakooperativ",
    "Europeiska Grupperingar för Territoriellt Samarbete (EGTS)", "Familjestiftelser", "Filial",
    "Försäkringsaktiebolag", "Försäkringsförening", "Gruvbolag", "Handelsbolag", "Hypoteksförening",
    "Ideell förening", "Juridisk form ej utredd", "Kommanditbolag", "Kommun", "Kommunförbund",
    "Kooperativ hyresrättsförening", "Landsting", "Medlemsbank", "Offentliga korporationer och anstalter",
    "Oskiftat dödsbo", "Partrederi", "Publikt aktiebolag", "Publikt bankaktiebolag",
    "Publikt försäkringsaktiebolag", "Regional statlig myndighet", "Registrerat trossamfund",
    "Sambruksförening", "Samfällighet", "Sparbank", "Statlig enhet", "Tjänstepensionsaktiebolag",
    "Tjänstepensionsförening", "Understödsföreningar och försäkringsföreningar", "Utländsk banks filial",
    "Utländsk juridisk person", "Värdepappersfonder", "Ömsesidigt försäkringsbolag",
    "Ömsesidigt tjänstepensionsbolag", "Övriga stiftelser eller fonder",
    "Övriga svenska juridiska personer bildade enligt särskild lagstiftning",
)
COMPANY_TYPES = {**COMPANY_TYPE_GROUPS, **{name.lower(): name for name in COMPANY_TYPE_NAMES}}

# ---- annual accounts -----------------------------------------------------------------

# The figures the site's accounts tab shows, section by section and in its
# order (its own table for Sweden, read from the page script 2026-12-02):
# (the site's code, the key it has in an answer, the kind of value).
# "money" is published in thousands of the accounts' currency and is
# returned in full units; "percent" and "ratio" are returned as written;
# "count" is a whole number.
ACCOUNT_SECTIONS = (
    ("salaries_and_dividend", (
        ("loner_styrelse_vd", "salaries_board_and_ceo", "money"),
        ("loner_ovriga", "salaries_other", "money"),
        ("SUB", "proposed_dividend", "money"),
    )),
    ("income_statement", (
        ("SI", "net_sales", "money"),
        ("ADR", "other_revenue", "money"),
        ("SDI", "revenue", "money"),
        ("BE", "change_in_inventory", "money"),
        ("summa_rorelsekostnader", "operating_expenses", "money"),
        ("resultat_e_avskrivningar", "operating_profit_after_depreciation", "money"),
        ("FI", "financial_income", "money"),
        ("FK", "financial_expenses", "money"),
        ("resultat_e_finansnetto", "profit_after_financial_items", "money"),
        ("ORS", "profit_before_tax", "money"),
        ("SKO", "tax_on_profit", "money"),
        ("DR", "net_profit", "money"),
    )),
    ("balance_sheet", (
        ("SIA", "intangible_fixed_assets", "money"),
        ("SVD", "tangible_fixed_assets", "money"),
        ("summa_finansiella_anltillg", "financial_fixed_assets", "money"),
        ("SFA", "fixed_assets", "money"),
        ("SV", "inventory", "money"),
        ("SF", "accounts_receivable", "money"),
        ("KBP", "cash_and_bank", "money"),
        ("SOM", "current_assets", "money"),
        ("SED", "total_assets", "money"),
        ("SIK", "unrestricted_equity", "money"),
        ("UTR", "untaxed_reserves", "money"),
        ("SEK", "equity", "money"),
        ("SAP", "provisions", "money"),
        ("summa_langfristiga_skulder", "long_term_liabilities", "money"),
        ("LG", "accounts_payable", "money"),
        ("SKG", "current_liabilities", "money"),
        ("SGE", "total_equity_and_liabilities", "money"),
    )),
    ("key_figures", (
        ("TR", "profit_margin_pct", "percent"),
        ("RG", "quick_ratio_pct", "percent"),
        ("EKA", "equity_ratio_pct", "percent"),
        ("GG", "debt_to_equity_ratio", "ratio"),
        ("avk_eget_kapital", "return_on_equity_pct", "percent"),
        ("avk_totalt_kapital", "return_on_total_capital_pct", "percent"),
        ("ANT", "employees", "count"),
        ("CPE", "personnel_cost_per_employee", "money"),
        ("EBITDA", "ebitda", "money"),
    )),
)
SHOWN_ACCOUNT_CODES = frozenset(code for _, rows in ACCOUNT_SECTIONS for code, _, _ in rows)

# Codes the site's data carries for a year and its accounts tab leaves out
# (config.ALLABOLAG_UNLISTED_FIGURES returns them as `other_figures`). The
# names are the site's own Swedish labels (its page text, 2026-12-02); a
# code without a label keeps its code as the name.
UNLISTED_ACCOUNT_LABELS = {
    "ADI": "Övriga rörelseintäkter",
    "ADK": "Övriga finansiella kostnader",
    "AK": "Aktiekapital",
    "RPE": "Omsättning per anställd i Tkr",
}

# A board's groups, as the site names them in its data.
ROLE_GROUPS = {"Management": "management", "Board": "board", "Revision": "audit", "Other": "other"}

PROTECTED_NAME = "Personuppgift Skyddad"      # what the site prints for a person with a protected identity

# ---- places --------------------------------------------------------------------------

MUNICIPALITIES_BY_COUNTY = {
    "Blekinge": (
        "Karlshamn", "Karlskrona", "Olofström", "Ronneby", "Sölvesborg",
    ),
    "Dalarna": (
        "Avesta", "Borlänge", "Falun", "Gagnef", "Hedemora", "Leksand", "Ludvika", "Malung-Sälen", "Mora",
        "Orsa", "Rättvik", "Smedjebacken", "Säter", "Vansbro", "Älvdalen",
    ),
    "Gotland": (
        "Gotland",
    ),
    "Gävleborg": (
        "Bollnäs", "Gävle", "Hofors", "Hudiksvall", "Ljusdal", "Nordanstig", "Ockelbo", "Ovanåker",
        "Sandviken", "Söderhamn",
    ),
    "Halland": (
        "Falkenberg", "Halmstad", "Hylte", "Kungsbacka", "Laholm", "Varberg",
    ),
    "Jämtland": (
        "Berg", "Bräcke", "Härjedalen", "Krokom", "Ragunda", "Strömsund", "Åre", "Östersund",
    ),
    "Jönköping": (
        "Aneby", "Eksjö", "Gislaved", "Gnosjö", "Habo", "Jönköping", "Mullsjö", "Nässjö", "Sävsjö",
        "Tranås", "Vaggeryd", "Vetlanda", "Värnamo",
    ),
    "Kalmar": (
        "Borgholm", "Emmaboda", "Hultsfred", "Högsby", "Kalmar", "Mönsterås", "Mörbylånga", "Nybro",
        "Oskarshamn", "Torsås", "Vimmerby", "Västervik",
    ),
    "Kronoberg": (
        "Alvesta", "Lessebo", "Ljungby", "Markaryd", "Tingsryd", "Uppvidinge", "Växjö", "Älmhult",
    ),
    "Norrbotten": (
        "Arjeplog", "Arvidsjaur", "Boden", "Gällivare", "Haparanda", "Jokkmokk", "Kalix", "Kiruna", "Luleå",
        "Pajala", "Piteå", "Älvsbyn", "Överkalix", "Övertorneå",
    ),
    "Skåne": (
        "Bjuv", "Bromölla", "Burlöv", "Båstad", "Eslöv", "Helsingborg", "Hässleholm", "Höganäs", "Hörby",
        "Höör", "Klippan", "Kristianstad", "Kävlinge", "Landskrona", "Lomma", "Lund", "Malmö", "Osby",
        "Perstorp", "Simrishamn", "Sjöbo", "Skurup", "Staffanstorp", "Svalöv", "Svedala", "Tomelilla",
        "Trelleborg", "Vellinge", "Ystad", "Ängelholm", "Åstorp", "Örkelljunga", "Östra Göinge",
    ),
    "Stockholm": (
        "Botkyrka", "Danderyd", "Ekerö", "Haninge", "Huddinge", "Järfälla", "Lidingö", "Nacka", "Norrtälje",
        "Nykvarn", "Nynäshamn", "Salem", "Sigtuna", "Sollentuna", "Solna", "Stockholm", "Sundbyberg",
        "Södertälje", "Tyresö", "Täby", "Upplands Väsby", "Upplands-Bro", "Vallentuna", "Vaxholm", "Värmdö",
        "Österåker",
    ),
    "Södermanland": (
        "Eskilstuna", "Flen", "Gnesta", "Katrineholm", "Nyköping", "Oxelösund", "Strängnäs", "Trosa",
        "Vingåker",
    ),
    "Uppsala": (
        "Enköping", "Heby", "Håbo", "Knivsta", "Tierp", "Uppsala", "Älvkarleby", "Östhammar",
    ),
    "Värmland": (
        "Arvika", "Eda", "Filipstad", "Forshaga", "Grums", "Hagfors", "Hammarö", "Karlstad", "Kil",
        "Kristinehamn", "Munkfors", "Storfors", "Sunne", "Säffle", "Torsby", "Årjäng",
    ),
    "Västerbotten": (
        "Bjurholm", "Dorotea", "Lycksele", "Malå", "Nordmaling", "Norsjö", "Robertsfors", "Skellefteå",
        "Sorsele", "Storuman", "Umeå", "Vilhelmina", "Vindeln", "Vännäs", "Åsele",
    ),
    "Västernorrland": (
        "Härnösand", "Kramfors", "Sollefteå", "Sundsvall", "Timrå", "Ånge", "Örnsköldsvik",
    ),
    "Västmanland": (
        "Arboga", "Fagersta", "Hallstahammar", "Kungsör", "Köping", "Norberg", "Sala", "Skinnskatteberg",
        "Surahammar", "Västerås",
    ),
    "Västra Götaland": (
        "Ale", "Alingsås", "Bengtsfors", "Bollebygd", "Borås", "Dals-Ed", "Essunga", "Falköping",
        "Färgelanda", "Grästorp", "Gullspång", "Göteborg", "Götene", "Herrljunga", "Hjo", "Härryda",
        "Karlsborg", "Kungälv", "Lerum", "Lidköping", "Lilla Edet", "Lysekil", "Mariestad", "Mark",
        "Mellerud", "Munkedal", "Mölndal", "Orust", "Partille", "Skara", "Skövde", "Sotenäs", "Stenungsund",
        "Strömstad", "Svenljunga", "Tanum", "Tibro", "Tidaholm", "Tjörn", "Tranemo", "Trollhättan",
        "Töreboda", "Uddevalla", "Ulricehamn", "Vara", "Vänersborg", "Vårgårda", "Åmål", "Öckerö",
    ),
    "Örebro": (
        "Askersund", "Degerfors", "Hallsberg", "Hällefors", "Karlskoga", "Kumla", "Laxå", "Lekeberg",
        "Lindesberg", "Ljusnarsberg", "Nora", "Örebro",
    ),
    "Östergötland": (
        "Boxholm", "Finspång", "Kinda", "Linköping", "Mjölby", "Motala", "Norrköping", "Söderköping",
        "Vadstena", "Valdemarsvik", "Ydre", "Åtvidaberg", "Ödeshög",
    ),
}

COUNTIES = tuple(MUNICIPALITIES_BY_COUNTY)
MUNICIPALITIES = tuple(name for names in MUNICIPALITIES_BY_COUNTY.values() for name in names)
_COUNTY_OF = {name.lower(): name for name in COUNTIES}
_MUNICIPALITY_OF = {name.lower(): name for name in MUNICIPALITIES}
_POSTCODE_RE = re.compile(r"^(\d{3})\s?(\d{2})$")


class UnknownPlace(ValueError):
    """A county or municipality the site does not have (api.py answers 404)."""


def _county_key(value):
    """'Stockholms län' / 'västra götalands län' -> 'stockholm' / 'västra götaland'."""
    key = " ".join((value or "").lower().split())
    if key.endswith((" län", " lan")):
        key = key[:-4].rstrip()
        if key not in _COUNTY_OF and key.endswith("s"):
            key = key[:-1]
    return key


def county(value):
    """A county as the site spells it ('västra götaland' or 'Västra
    Götalands län' -> 'Västra Götaland')."""
    found = _COUNTY_OF.get(_county_key(value))
    if not found:
        raise UnknownPlace("Must be one of Sweden's 21 counties (Stockholm, Skåne, Västra Götaland, …): "
                           "/allabolag/locations/list has them all.")
    return found


def municipality(value):
    """A municipality as the site spells it ('solna' -> 'Solna')."""
    found = _MUNICIPALITY_OF.get((value or "").strip().lower())
    if not found:
        raise UnknownPlace("Must be one of Sweden's 290 municipalities (Stockholm, Göteborg, Solna, …): "
                           "/allabolag/locations/list has them all.")
    return found


def city(value):
    """A postal town for the search's `postplace` filter. The site matches
    it letter for letter and publishes no list of them, so a value typed
    all in lower or upper case is given the capitals Swedish place names
    have ('kista' -> 'Kista', 'västra frölunda' -> 'Västra Frölunda')."""
    text = " ".join((value or "").split())
    if text and (text == text.lower() or text == text.upper()):
        text = "-".join(" ".join(word[:1].upper() + word[1:].lower() for word in part.split(" "))
                        for part in text.split("-"))
    return text


def postcode(value):
    """A Swedish postcode as the site's filter takes it: '11120' or
    '111 20' -> '111 20'."""
    match = _POSTCODE_RE.match((value or "").strip())
    if not match:
        raise ValueError("Must be a Swedish postcode: five digits (111 20 or 11120).")
    return f"{match.group(1)} {match.group(2)}"


def places(value):
    """The `location` filter of the list pages: one or more counties or
    municipalities, comma-separated -> the site's spellings, comma-joined.
    A name that is both a county and a municipality (Stockholm, Uppsala,
    Gotland, Kalmar, Jönköping, Örebro) is sent as that one name, as the
    site's own picker does."""
    names = []
    for part in str(value or "").split(","):
        text = " ".join(part.split())
        if not text:
            continue
        key = text.lower()
        found = _COUNTY_OF.get(key) or _MUNICIPALITY_OF.get(key) or _COUNTY_OF.get(_county_key(key))
        if not found:
            raise UnknownPlace(f"'{text}' is not a Swedish county or municipality as the site names them "
                               "(Stockholm, Västra Götaland, Solna, …): /allabolag/locations/list has them all.")
        if found not in names:
            names.append(found)
    if not names:
        raise ValueError("Must name a county or a municipality (Stockholm, Västra Götaland, Solna, …).")
    if len(names) > 10:
        raise ValueError("At most 10 places.")
    return ",".join(names)


def sni_code(value):
    """An SNI industry code as the site's filter takes it, with the dot
    after its first two digits: '55101' or '55.101' -> '55.101', '55' ->
    '55'. Several, comma-separated, stay comma-separated."""
    codes = []
    for part in str(value or "").split(","):
        digits = part.strip().replace(".", "")
        if not digits:
            continue
        if not re.match(r"^\d{2,5}$", digits):
            raise ValueError("Must be an SNI code of 2 to 5 digits (55, 55.1, 55.101 or 55101); several are "
                             "comma-separated. /allabolag/industries/list?type=sni has them all.")
        code = digits if len(digits) == 2 else f"{digits[:2]}.{digits[2:]}"
        if code not in codes:
            codes.append(code)
    if not codes:
        raise ValueError("Must be an SNI code of 2 to 5 digits (55.101).")
    if len(codes) > 10:
        raise ValueError("At most 10 SNI codes.")
    return ",".join(codes)
