"""Offline tests for the Allabolag transport: how a call is addressed, the
build id (read once, read again when a release changed it, the page behind
the data route), the redirect of an organisation number, and what each
answer is read as.

    python -m pytest allabolag/test_fetch.py -q

No network: egress.exit_session is replaced by a fake that answers from a
script and records what it was sent.
"""
import json
import os
import sys

import pytest

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import config  # noqa: E402
from allabolag import fetch  # noqa: E402

SITE = "https://www.allabolag.se"
NOT_FOUND_PAGE = '<!DOCTYPE html><html><body><script id="__NEXT_DATA__" type="application/json">{"page":"/404","props":{"pageProps":{}},"buildId":"b2"}</script></body></html>'


def page_with(props, page="/company/[companyId]", build="b2"):
    document = json.dumps({"props": {"pageProps": props}, "page": page, "buildId": build})
    return f'<html><body><script id="__NEXT_DATA__" type="application/json">{document}</script></body></html>'


class Response:
    def __init__(self, status=200, payload=None, text=None):
        self.status_code = status
        self.text = text if text is not None else json.dumps(payload)
        self.headers = {}


class Session:
    def __init__(self, state):
        self.state = state
        self.closed = False

    def get(self, url, headers=None, timeout=None):
        self.state.log.append((url, dict(headers or {})))
        for prefix, answers in self.state.script:
            if url.startswith(SITE + prefix) and answers:
                answer = answers.pop(0) if len(answers) > 1 else answers[0]
                if isinstance(answer, Exception):
                    raise answer
                return answer
        raise AssertionError(f"no answer scripted for {url}")

    def close(self):
        self.closed = True


@pytest.fixture
def site(monkeypatch):
    """A fake site: `site.on(path prefix, *answers)` scripts what calls get
    (the last answer repeats), `site.log` is what was sent."""
    class State:
        pass
    state = State()
    state.log, state.script, state.sessions = [], [], []
    state.on = lambda prefix, *answers: state.script.insert(0, (prefix, list(answers)))
    state.urls = lambda: [url[len(SITE):] for url, _ in state.log]

    def exit_session(exit_name, impersonate=None):
        assert exit_name == config.ALLABOLAG_EXIT and impersonate == "chrome"
        session = Session(state)
        state.sessions.append(session)
        return session

    monkeypatch.setattr(fetch.egress, "exit_session", exit_session)
    monkeypatch.setattr(config, "RETRY_BACKOFF", 0)
    fetch._drop_session()
    fetch._build_ids.reset()
    state.on("/api/build-id", Response(200, {"buildId": "b1"}))
    yield state
    fetch._drop_session()
    fetch._build_ids.reset()


COMPANY = {"pageProps": {"company": {"companyId": "2JZRZHCI5YH9F", "orgnr": "5562514272"}}}


# ---- addressing ----------------------------------------------------------------------

def test_a_company_is_read_from_the_data_route_with_the_routers_headers(site):
    site.on("/_next/data/b1/company/2JZRZHCI5YH9F.json", Response(200, COMPANY))
    assert fetch.fetch_company("2JZRZHCI5YH9F") == COMPANY["pageProps"]
    assert site.urls() == ["/api/build-id", "/_next/data/b1/company/2JZRZHCI5YH9F.json"]
    api_headers, data_headers = site.log[0][1], site.log[1][1]
    assert data_headers == fetch.NEXT_DATA_HEADERS and data_headers["x-nextjs-data"] == "1"
    assert api_headers == fetch.API_HEADERS and api_headers["content-type"] == "application/json"
    # the session sets its own language and browser headers: none is written here
    for headers in (fetch.NEXT_DATA_HEADERS, fetch.API_HEADERS, fetch.PAGE_HEADERS):
        assert not {"accept-language", "user-agent", "cookie"} & set(headers)


def test_the_build_id_is_read_once_for_every_call(site):
    site.on("/_next/data/b1/", Response(200, COMPANY))
    fetch.fetch_company("2JZRZHCI5YH9F")
    fetch.fetch_company("2K2GXM5I5YH40")
    assert site.urls().count("/api/build-id") == 1
    assert fetch.build_id() == "b1"


def test_the_query_is_written_as_the_site_writes_it(site):
    site.on("/_next/data/b1/segmentation.json", Response(200, {"pageProps": {"numberOfHits": 0}}))
    fetch.fetch_segmentation({"location": "Solna,Uppsala,111 20", "proffIndustryCode": "10006755,10239424", "sort": None, "phone": "true"})
    assert site.urls()[-1] == "/_next/data/b1/segmentation.json?location=Solna,Uppsala,111%2020&proffIndustryCode=10006755,10239424&phone=true"
    site.on("/_next/data/b1/search.json", Response(200, {"pageProps": {"hydrationData": {"searchStore": {}}}}))
    fetch.fetch_search({"q": "Västra Götaland & co", "page": 2})
    assert site.urls()[-1] == "/_next/data/b1/search.json?q=V%C3%A4stra%20G%C3%B6taland%20%26%20co&page=2"


def test_an_organisation_number_is_redirected_to_the_record(site):
    moved = {"pageProps": {"__N_REDIRECT": "/foretag/grinda-w%C3%A4rdshus-ab/vaxholm/restauranger/2JZRZHCI5YH9F", "__N_REDIRECT_STATUS": 302}}
    site.on("/_next/data/b1/company/5562514272.json", Response(200, moved))
    site.on("/_next/data/b1/company/2JZRZHCI5YH9F.json", Response(200, COMPANY))
    assert fetch.fetch_company("5562514272") == COMPANY["pageProps"]
    assert site.urls()[1:] == ["/_next/data/b1/company/5562514272.json", "/_next/data/b1/company/2JZRZHCI5YH9F.json"]


def test_a_redirect_that_never_ends_is_an_upstream_error(site):
    site.on("/_next/data/b1/company/", Response(200, {"pageProps": {"__N_REDIRECT": "/foretag/a/b/c/5562514272"}}))
    with pytest.raises(fetch.AllabolagUpstreamError, match="kept redirecting"):
        fetch.fetch_company("5562514272")
    assert len(site.log) == 1 + fetch.MAX_REDIRECTS + 1


# ---- not found, and an old build id --------------------------------------------------

def test_an_unknown_company_is_not_found_and_not_retried(site):
    site.on("/_next/data/b1/company/", Response(404, {"notFound": True}))
    with pytest.raises(fetch.AllabolagNotFound, match="company 2JZRZHCI5YH9X not found"):
        fetch.fetch_company("2JZRZHCI5YH9X")
    assert len(site.log) == 2


def test_an_old_build_id_is_read_again_once(site):
    site.on("/api/build-id", Response(200, {"buildId": "b1"}), Response(200, {"buildId": "b2"}))
    site.on("/_next/data/b1/", Response(404, text=NOT_FOUND_PAGE))
    site.on("/_next/data/b2/company/2JZRZHCI5YH9F.json", Response(200, COMPANY))
    assert fetch.build_id() == "b1"
    fetch._build_ids._last_mint[""] -= fetch.BUILD_ID_REFRESH_INTERVAL + 1      # the release came later than the first read
    assert fetch.fetch_company("2JZRZHCI5YH9F") == COMPANY["pageProps"]
    assert site.urls() == ["/api/build-id", "/_next/data/b1/company/2JZRZHCI5YH9F.json", "/api/build-id",
                           "/_next/data/b2/company/2JZRZHCI5YH9F.json"]
    assert fetch.build_id() == "b2"


def test_a_404_page_on_a_build_id_just_read_goes_to_the_page_without_another_read(site):
    site.on("/_next/data/b1/", Response(404, text=NOT_FOUND_PAGE))
    site.on("/foretag/-/-/-/2JZRZHCI5YH9F", Response(200, text=page_with(COMPANY["pageProps"])))
    assert fetch.fetch_company("2JZRZHCI5YH9F") == COMPANY["pageProps"]
    assert site.urls() == ["/api/build-id", "/_next/data/b1/company/2JZRZHCI5YH9F.json", "/foretag/-/-/-/2JZRZHCI5YH9F"]


def test_the_page_stands_behind_a_data_route_that_stays_out(site):
    site.on("/_next/data/", Response(404, text=NOT_FOUND_PAGE))
    site.on("/foretag/-/-/-/2JZRZHCI5YH9F", Response(200, text=page_with(COMPANY["pageProps"])))
    assert fetch.fetch_company("2JZRZHCI5YH9F") == COMPANY["pageProps"]
    assert site.urls()[-1] == "/foretag/-/-/-/2JZRZHCI5YH9F"
    assert site.log[-1][1] == fetch.PAGE_HEADERS


def test_the_page_stands_in_when_no_build_id_can_be_read(site):
    site.on("/api/build-id", Response(500, text="oops"))
    site.on("/", Response(500, text="oops"))
    site.on("/konkurser", Response(200, text=page_with({"liquidations": {"hits": 0, "companies": []}}, "/liquidation-establishments/liquidations")))
    assert fetch.fetch_liquidations({"location": "Solna"}) == {"liquidations": {"hits": 0, "companies": []}}
    assert site.urls()[-1] == "/konkurser?location=Solna"


def test_the_page_stands_in_when_an_old_build_id_cannot_be_read_again(site):
    site.on("/", Response(500, text="oops"))
    site.on("/api/build-id", Response(200, {"buildId": "b1"}), Response(500, text="oops"))
    site.on("/_next/data/b1/", Response(404, text=NOT_FOUND_PAGE))
    site.on("/foretag/-/-/-/2JZRZHCI5YH9F", Response(200, text=page_with(COMPANY["pageProps"])))
    assert fetch.build_id() == "b1"
    fetch._build_ids._last_mint[""] -= fetch.BUILD_ID_REFRESH_INTERVAL + 1      # the release came later than the first read
    assert fetch.fetch_company("2JZRZHCI5YH9F") == COMPANY["pageProps"]
    assert site.urls()[-1] == "/foretag/-/-/-/2JZRZHCI5YH9F"


def test_the_home_page_names_the_build_id_when_the_call_does_not(site):
    site.on("/api/build-id", Response(200, text="<html>"))
    site.on("/", Response(200, text=page_with({}, "/", build="b9")))
    site.on("/_next/data/b9/", Response(200, COMPANY))
    fetch.fetch_company("2JZRZHCI5YH9F")
    assert fetch.build_id() == "b9"


def test_an_unknown_company_on_the_page_is_not_found(site):
    site.on("/_next/data/", Response(404, text=NOT_FOUND_PAGE))
    site.on("/foretag/", Response(404, text=NOT_FOUND_PAGE))
    with pytest.raises(fetch.AllabolagNotFound):
        fetch.fetch_company("2JZRZHCI5YH9X")
    site.on("/foretag/", Response(200, text=NOT_FOUND_PAGE))       # the 404 page served with a 200 is still not a company
    with pytest.raises(fetch.AllabolagNotFound):
        fetch.fetch_page_data("/foretag/-/-/-/2JZRZHCI5YH9X", None, "company")


# ---- refusals ------------------------------------------------------------------------

def test_a_refusal_is_retried_on_a_new_session_and_then_reported(site):
    site.on("/_next/data/b1/", Response(403, text="<html>Request blocked.</html>"))
    with pytest.raises(fetch.AllabolagBlocked, match="HTTP 403"):
        fetch.fetch_company("2JZRZHCI5YH9F")
    tries = [url for url in site.urls() if url.startswith("/_next/data/")]
    assert len(tries) == config.MAX_RETRIES
    assert len(site.sessions) == config.MAX_RETRIES and all(session.closed for session in site.sessions)


def test_a_passing_retry_answers(site):
    site.on("/_next/data/b1/", Response(503, text="busy"), ConnectionError("reset"), Response(200, COMPANY))
    assert fetch.fetch_company("2JZRZHCI5YH9F") == COMPANY["pageProps"]


def test_an_answer_without_page_data_is_a_block(site):
    site.on("/_next/data/b1/", Response(200, text="<html>hello</html>"))
    with pytest.raises(fetch.AllabolagBlocked, match="no page data"):
        fetch.fetch_company("2JZRZHCI5YH9F")


def test_each_list_checks_that_its_data_is_there(site):
    site.on("/_next/data/b1/", Response(200, {"pageProps": {}}))
    for call in (fetch.fetch_segmentation, fetch.fetch_liquidations, fetch.fetch_establishments):
        with pytest.raises(fetch.AllabolagUpstreamError):
            call({})
    with pytest.raises(fetch.AllabolagUpstreamError):
        fetch.fetch_search({"q": "x"})


# ---- the JSON API --------------------------------------------------------------------

def test_api_calls_and_what_their_answers_mean(site):
    site.on("/api/company/legal/5567037485/corporateStructure", Response(200, {"tree": {"name": "x"}, "corporateAccounts": []}))
    assert fetch.fetch_group("5567037485")["tree"] == {"name": "x"}
    site.on("/api/company/legal/5562514272/corporateStructure", Response(404, {"httpCode": 404, "name": "NotFoundError", "message": ""}))
    with pytest.raises(fetch.AllabolagNotFound):
        fetch.fetch_group("5562514272")
    site.on("/api/company/legal/5567037485/businessunits", Response(200, {"hits": 0, "companies": []}))
    assert fetch.fetch_offices("5567037485") == {"hits": 0, "companies": []}
    site.on("/api/company/legal/5567037485/events", Response(200, {"hits": 0, "events": []}))
    assert fetch.fetch_events("5567037485")["events"] == []
    site.on("/api/company/suggest", Response(200, [{"name": "Spotify AB"}]))
    assert fetch.fetch_suggestions("spotify") == [{"name": "Spotify AB"}]
    assert site.urls()[-1] == "/api/company/suggest?query=spotify"
    site.on("/api/company/suggest", Response(400, {"error": "'query' must be at least 2 chars"}))
    with pytest.raises(fetch.AllabolagBadRequest, match="at least 2 chars"):
        fetch.fetch_suggestions("s")
    site.on("/api/industries/proff", Response(200, text="<html>"))
    with pytest.raises(fetch.AllabolagBlocked, match="non-JSON"):
        fetch.fetch_industries()
    site.on("/api/locations", Response(200, {"children": []}))
    assert fetch.fetch_locations() == {"children": []}
    site.on("/api/industries/nace", Response(200, []))
    with pytest.raises(fetch.AllabolagUpstreamError, match="answered no list"):
        fetch.fetch_sni_codes()


def test_a_person_is_read_from_the_call_and_from_the_page_data_behind_it(site):
    person = {"personId": "10546585", "name": "Jan Stefan Pfister"}
    site.on("/api/search/persons/businessperson/10546585", Response(200, person))
    assert fetch.fetch_person("10546585") == person
    site.on("/api/search/persons/businessperson/99999999", Response(404, text="null"))
    with pytest.raises(fetch.AllabolagNotFound, match="person 99999999 not found"):
        fetch.fetch_person("99999999")
    # the call itself failing: the person page's data carries the same object
    site.on("/api/search/persons/businessperson/10546585", Response(500, text="oops"))
    site.on("/_next/data/b1/role/10546585.json", Response(200, {"pageProps": {"rolePerson": person}}))
    assert fetch.fetch_person("10546585") == person
    site.on("/_next/data/b1/role/10546585.json", Response(200, {"pageProps": {"rolePerson": None}}))
    with pytest.raises(fetch.AllabolagNotFound):
        fetch.fetch_person("10546585")


def test_the_error_classes_map_to_the_shared_taxonomy():
    from scraper_errors import BadRequest, Blocked, NotFound, UpstreamError
    assert issubclass(fetch.AllabolagBlocked, (fetch.AllabolagUpstreamError, Blocked))
    assert issubclass(fetch.AllabolagUpstreamError, UpstreamError)
    assert issubclass(fetch.AllabolagNotFound, NotFound) and issubclass(fetch.AllabolagBadRequest, BadRequest)
    assert not issubclass(fetch.AllabolagNotFound, UpstreamError)
