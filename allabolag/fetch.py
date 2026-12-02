"""Allabolag transport: plain curl_cffi with chrome TLS on the data
www.allabolag.se serves its own pages with. No browser, no login, no cookie
and no token. One session per request thread on the exit
config.ALLABOLAG_EXIT names (the server's own IP in production); a
retryable failure drops the session, so the retry rides a fresh connection.

The site is a Next.js app, and answers three kinds of call (all 200 on
2026-12-02):

  page data   GET /_next/data/<build>/<route>.json?<the page's query>
              what a page is rendered from, as JSON ({"pageProps": ...}):
      company/<id>         one company in full (an organisation number is
                           answered with a redirect to the record's own
                           link: {"pageProps": {"__N_REDIRECT": "/foretag/
                           .../<id>"}}, followed here)
      search?q=            the search page: companies, companies by name,
                           deregistered companies and people, each with a
                           page param of its own (page, nspage, iapage,
                           bppage)
      segmentation         the filter list ("Segmentering"), 10 a page
      liquidation-establishments/liquidations     bankruptcies, 10 a page
      liquidation-establishments/establishments   new companies, 10 a page
      role/<id>            a person (the fallback of the person call)
    <build> is the site's build id (GET /api/build-id); it changes with
    every release. A call with an old one answers the 404 PAGE, a record
    that does not exist answers 404 with {"notFound": true}: the first
    reads the build id again (once per release for all threads, through
    an identity pool), the second is a NotFound.

  the page    GET the page itself; the same pageProps sit in its
              <script id="__NEXT_DATA__">. Read only when the data route
              cannot be (no build id, or still the 404 page with a fresh
              one).

  JSON API    GET /api/...
      build-id                                    {"buildId": ...}
      search/persons/businessperson/<id>          a person in full
      company/legal/<org number>/corporateStructure   the group tree (404
                                                  for a company in no group)
      company/legal/<org number>/businessunits    every workplace
      company/legal/<org number>/events           the 3 latest registry events
      company/suggest?query=                      5 name suggestions
      industries/proff, industries/nace, locations    the filter lists
    The company/legal calls take the bare 10-digit organisation number (a
    sole trader's 14-digit code), never the company id.

A page past a list's cap (page 401 of a search, 1001 of a list) answers
HTTP 500; the schemas stop at the cap.

Failure taxonomy (scraper_errors, mapped to HTTP by route_glue):
  AllabolagUpstreamError  transport failure / 5xx / unexpected body   retryable
  AllabolagBlocked        403 / 429 (the site answers 403 "Request
                          blocked" outside the countries it serves)   retryable
  AllabolagBadRequest     the site rejected the parameters (400)       never retried
  AllabolagNotFound       unknown company / person                     never retried
"""
import json
import re
import threading
from urllib.parse import quote, urlencode

import config
import egress
import identity_pool
from allabolag.refs import SITE, path_id
from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
from scraper_utils import retry, sessions

IMPERSONATE = "chrome"
DATA_TIMEOUT = 25
PAGE_TIMEOUT = 30               # a page is 0.3-0.7 MB
BUILD_ID_REFRESH_INTERVAL = 60  # seconds between two reads of the build id: a 404 page on a fresh one is not a release
MAX_REDIRECTS = 2               # an organisation number -> the record's link (one hop seen)

# What the site's own router sends for a page's data.
NEXT_DATA_HEADERS = {
    "accept": "*/*",
    "x-nextjs-data": "1",
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "priority": "u=1, i",
}
# What the pages' scripts send to /api/... (the referer is the page that calls).
API_HEADERS = {
    "accept": "*/*",
    "content-type": "application/json",
    "referer": SITE + "/",
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-origin",
    "priority": "u=1, i",
}
# A page opened in a new tab.
PAGE_HEADERS = {
    "accept": ("text/html,application/xhtml+xml,application/xml;q=0.9,image/jxl,image/avif,image/webp,"
               "image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
    "priority": "u=0, i",
    "sec-fetch-dest": "document",
    "sec-fetch-mode": "navigate",
    "sec-fetch-site": "none",
    "sec-fetch-user": "?1",
    "upgrade-insecure-requests": "1",
}

# The page behind each data route (the site's own Swedish paths).
SEARCH_PAGE = "/bransch-s%C3%B6k"
SEGMENTATION_PAGE = "/segmentering"
LIQUIDATIONS_PAGE = "/konkurser"
ESTABLISHMENTS_PAGE = "/nystartade"

_NEXT_DATA_RE = re.compile(r'<script id="__NEXT_DATA__" type="application/json"[^>]*>(.*?)</script>', re.S)
_STALE = object()       # the data route answered the 404 page: the build id is old


class AllabolagUpstreamError(UpstreamError):
    """Transport failure, 5xx or an unexpected payload — retryable."""


class AllabolagBlocked(AllabolagUpstreamError, Blocked):
    """403 / 429, or a page where JSON was expected — retryable."""


class AllabolagBadRequest(BadRequest):
    """The site rejected the parameters (HTTP 400) — never retried."""


class AllabolagNotFound(NotFound):
    """No such company or person — never retried."""


# ---- sessions ------------------------------------------------------------------------

# One curl session per request thread (a curl handle must not be shared
# across threads). The calls are stateless: no cookie or token is carried.
_local = threading.local()


def _session():
    return sessions.thread_session(
        _local, lambda: egress.exit_session(config.ALLABOLAG_EXIT, impersonate=IMPERSONATE))


def _drop_session():
    """Close the thread's session so the retry rides a fresh connection / exit."""
    sessions.drop(_local)


def _retrying(fn):
    """fn() under the shared retry policy: only AllabolagUpstreamError
    (Blocked included) is retried; NotFound and BadRequest surface at once."""
    return retry.run(fn, config, AllabolagUpstreamError, lambda e: _drop_session())


# ---- one request ---------------------------------------------------------------------

def _query(params):
    """The query string as the site's own links write it: spaces as %20
    and the commas of a list of values left as they are."""
    pairs = [(key, value) for key, value in (params or {}).items() if value not in (None, "")]
    return urlencode(pairs, quote_via=quote, safe=",") if pairs else ""


def _url(path, params=None):
    query = _query(params)
    return f"{SITE}{path}?{query}" if query else f"{SITE}{path}"


def _send(url, headers, timeout, label):
    try:
        return _session().get(url, headers=headers, timeout=timeout)
    except Exception as e:
        raise AllabolagUpstreamError(f"request failed for {label}: {type(e).__name__}: {e}")


def _decoded(resp):
    """The JSON a response holds, or None when its body is not JSON."""
    try:
        return json.loads(resp.text)
    except Exception:
        return None


def _refuse(resp, label):
    """Raise the error a failed status stands for (never returns for one)."""
    status = resp.status_code
    if status in (401, 403, 429):
        raise AllabolagBlocked(f"HTTP {status} for {label}")
    if status != 200:
        raise AllabolagUpstreamError(f"HTTP {status} for {label}")


# ---- the build id --------------------------------------------------------------------

def _mint_build_id(key, hint):
    """The pool's mint: the site's current build id, from its own
    /api/build-id call, else from the home page's data."""
    def once():
        resp = _send(_url("/api/build-id"), API_HEADERS, DATA_TIMEOUT, "build id")
        payload = _decoded(resp) if resp.status_code == 200 else None
        value = payload.get("buildId") if isinstance(payload, dict) else None
        if value:
            return str(value)
        resp = _send(SITE + "/", PAGE_HEADERS, PAGE_TIMEOUT, "home page")
        _refuse(resp, "home page")
        value = (_embedded(resp.text) or {}).get("buildId")
        if not value:
            raise AllabolagUpstreamError("the site named no build id")
        return str(value)
    return _retrying(once)


# One build id for every thread; a 404 page re-reads it once per release
# (the other threads get the winner's), at most once a minute.
_build_ids = identity_pool.Pool("allabolag-build-id", _mint_build_id, min_interval=BUILD_ID_REFRESH_INTERVAL)


def build_id():
    """The site's current build id (shared by every thread)."""
    return _build_ids.get().value


# ---- page data -----------------------------------------------------------------------

def _embedded(html):
    """The data a page carries in its __NEXT_DATA__ script, or None."""
    match = _NEXT_DATA_RE.search(html or "")
    if not match:
        return None
    try:
        return json.loads(match.group(1))
    except Exception:
        return None


def _data_once(build, route, params, label):
    """One call of a page's data route -> {"pageProps": ...}, or _STALE
    when the site answered its 404 page (an old build id)."""
    def once():
        resp = _send(_url(f"/_next/data/{build}/{route}.json", params), NEXT_DATA_HEADERS, DATA_TIMEOUT, label)
        payload = _decoded(resp)
        if resp.status_code == 404:
            if isinstance(payload, dict) and payload.get("notFound"):
                raise AllabolagNotFound(f"{label} not found")
            return _STALE
        _refuse(resp, label)
        if not isinstance(payload, dict) or not isinstance(payload.get("pageProps"), dict):
            raise AllabolagBlocked(f"no page data for {label}: {resp.text[:120]!r}")
        return payload
    return _retrying(once)


def fetch_page_data(page_path, params, label):
    """The same data, read from the page itself. The site's 404 page ->
    NotFound."""
    def once():
        resp = _send(_url(page_path, params), PAGE_HEADERS, PAGE_TIMEOUT, label)
        if resp.status_code == 404:
            raise AllabolagNotFound(f"{label} not found")
        _refuse(resp, label)
        document = _embedded(resp.text)
        props = ((document or {}).get("props") or {}).get("pageProps")
        if not isinstance(props, dict):
            raise AllabolagBlocked(f"no page data in the page of {label}")
        if document.get("page") == "/404":
            raise AllabolagNotFound(f"{label} not found")
        return {"pageProps": props}
    return _retrying(once)


def _page_data(route, page_path, params, label):
    """A page's data: its data route, with the build id read again once
    when it turned old, and the page itself when the route stays out."""
    try:
        used = _build_ids.get()
    except AllabolagUpstreamError:
        return fetch_page_data(page_path, params, label)
    payload = _data_once(used.value, route, params, label)
    if payload is _STALE:
        try:
            fresh = _build_ids.get(replace=used)
        except AllabolagUpstreamError:
            fresh = used        # the build id could not be read again: the page stands in
        if fresh.value != used.value:
            payload = _data_once(fresh.value, route, params, label)
    if payload is _STALE:
        payload = fetch_page_data(page_path, params, label)
    return payload


def fetch_company(company):
    """One company's page data, for an organisation number or a company
    id -> pageProps ({company, trademarks, relatedCompanies, ...}).
    Unknown -> NotFound."""
    label = f"company {company}"
    target = company
    for _ in range(MAX_REDIRECTS + 1):
        route = f"company/{quote(str(target), safe='')}"
        props = _page_data(route, f"/foretag/-/-/-/{quote(str(target), safe='')}", None, label)["pageProps"]
        moved = props.get("__N_REDIRECT")
        if not moved:
            if not isinstance(props.get("company"), dict):
                raise AllabolagUpstreamError(f"{label} answered no company: {str(props)[:120]!r}")
            return props
        target = path_id(moved)
        if not target:
            break
    raise AllabolagUpstreamError(f"{label}: the site kept redirecting")


def fetch_search(params):
    """The search page's data for its query params (q, page, nspage,
    iapage, bppage, sort, county, municipality, postplace) -> pageProps."""
    props = _page_data("search", SEARCH_PAGE, params, f"search {params.get('q')!r}")["pageProps"]
    if not isinstance((props.get("hydrationData") or {}).get("searchStore"), dict):
        raise AllabolagUpstreamError(f"search {params.get('q')!r} answered no result lists")
    return props


def fetch_segmentation(params):
    """One page of the filter list -> pageProps ({companies, numberOfHits,
    pagination, limits, ...})."""
    props = _page_data("segmentation", SEGMENTATION_PAGE, params, "company list")["pageProps"]
    if "numberOfHits" not in props:
        raise AllabolagUpstreamError(f"the company list answered no count: {str(props)[:120]!r}")
    return props


def fetch_liquidations(params):
    """One page of bankruptcies and liquidations -> pageProps
    ({liquidations: {hits, pages, currentPage, companies}, histogram})."""
    props = _page_data("liquidation-establishments/liquidations", LIQUIDATIONS_PAGE, params, "insolvencies")["pageProps"]
    if not isinstance(props.get("liquidations"), dict):
        raise AllabolagUpstreamError(f"the insolvency list answered no rows: {str(props)[:120]!r}")
    return props


def fetch_establishments(params):
    """One page of newly registered companies -> pageProps
    ({establishments: {hits, pages, currentPage, companies}, histogram})."""
    props = _page_data("liquidation-establishments/establishments", ESTABLISHMENTS_PAGE, params, "new companies")["pageProps"]
    if not isinstance(props.get("establishments"), dict):
        raise AllabolagUpstreamError(f"the new-company list answered no rows: {str(props)[:120]!r}")
    return props


# ---- the JSON API --------------------------------------------------------------------

def _api(path, params, label, referer=None):
    """GET /api/... -> the decoded JSON (a dict or a list). 404 -> NotFound,
    400 -> BadRequest with the site's message."""
    headers = {**API_HEADERS, "referer": referer} if referer else API_HEADERS

    def once():
        resp = _send(_url("/api" + path, params), headers, DATA_TIMEOUT, label)
        status = resp.status_code
        if status == 404:
            raise AllabolagNotFound(f"{label} not found")
        if status == 400:
            payload = _decoded(resp)
            said = (payload.get("message") or payload.get("error")) if isinstance(payload, dict) else None
            raise AllabolagBadRequest(str(said)[:200] if said else f"the site rejected {label}")
        _refuse(resp, label)
        payload = _decoded(resp)
        if not isinstance(payload, (dict, list)):
            raise AllabolagBlocked(f"non-JSON answer for {label}: {resp.text[:120]!r}")
        return payload
    return _retrying(once)


def fetch_person(person_id):
    """One person in full ({name, personId, yearOfBirth, gender, roles,
    connections, industryConnections, ...}). Unknown -> NotFound. When the
    call itself fails, the person page's data carries the same object."""
    label = f"person {person_id}"
    try:
        payload = _api(f"/search/persons/businessperson/{quote(str(person_id), safe='')}", None, label)
    except AllabolagNotFound:
        raise
    except AllabolagUpstreamError:
        route = f"role/{quote(str(person_id), safe='')}"
        payload = _page_data(route, f"/befattning/-/-/{quote(str(person_id), safe='')}", None, label)["pageProps"].get("rolePerson")
    if not isinstance(payload, dict) or not payload.get("personId"):
        raise AllabolagNotFound(f"{label} not found")
    return payload


def fetch_group(legal_id):
    """A company's group tree ({tree, corporateAccounts}), by organisation
    number. A company in no group -> NotFound."""
    payload = _api(f"/company/legal/{quote(str(legal_id), safe='')}/corporateStructure", None, f"group of {legal_id}")
    if not isinstance(payload, dict) or not isinstance(payload.get("tree"), dict):
        raise AllabolagUpstreamError(f"group of {legal_id} answered no tree: {str(payload)[:120]!r}")
    return payload


def fetch_offices(legal_id):
    """Every workplace of a company ({hits, companies}), by organisation
    number; an unknown number answers an empty list."""
    payload = _api(f"/company/legal/{quote(str(legal_id), safe='')}/businessunits", None, f"offices of {legal_id}")
    if not isinstance(payload, dict) or not isinstance(payload.get("companies"), list):
        raise AllabolagUpstreamError(f"offices of {legal_id} answered no list: {str(payload)[:120]!r}")
    return payload


def fetch_events(legal_id):
    """The latest registry events of a company ({hits, events}), by
    organisation number."""
    payload = _api(f"/company/legal/{quote(str(legal_id), safe='')}/events", None, f"events of {legal_id}")
    if not isinstance(payload, dict) or not isinstance(payload.get("events"), list):
        raise AllabolagUpstreamError(f"events of {legal_id} answered no list: {str(payload)[:120]!r}")
    return payload


def fetch_suggestions(query):
    """Up to 5 companies whose name starts like `query` (2+ characters)."""
    payload = _api("/company/suggest", {"query": query}, f"suggestions {query!r}")
    if not isinstance(payload, list):
        raise AllabolagUpstreamError(f"suggestions {query!r} answered no list: {str(payload)[:120]!r}")
    return payload


def _reference_list(path, label):
    payload = _api(path, None, label)
    if not isinstance(payload, list) or not payload:
        raise AllabolagUpstreamError(f"{label} answered no list: {str(payload)[:120]!r}")
    return payload


def fetch_industries():
    """The site's own industries: [{code, name}] (712 on 2026-12-02)."""
    return _reference_list("/industries/proff", "industries")


def fetch_sni_codes():
    """The SNI classification: [{id, text, groupId, groupText, ...}] (1,883)."""
    return _reference_list("/industries/nace", "SNI codes")


def fetch_locations():
    """Sweden -> counties -> municipalities, as one tree."""
    payload = _api("/locations", None, "locations")
    if not isinstance(payload, dict) or not isinstance(payload.get("children"), list):
        raise AllabolagUpstreamError(f"locations answered no tree: {str(payload)[:120]!r}")
    return payload
