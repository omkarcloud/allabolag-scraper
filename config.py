"""Configuration for the Allabolag Scraper. Everything can be set with an environment
variable; the defaults work out of the box.

    PORT              port the API listens on (default 8000)
    ALLABOLAG_PROXY   proxy URL for every request, e.g. http://user:pass@host:port
                      (default: none, requests go out from your own connection).
                      Your own connection works from Sweden, the rest of Europe and
                      the US. Allabolag answers HTTP 403 "Request blocked" in some
                      countries (India, Korea and Taiwan were refused): from there,
                      set this to a datacenter proxy in Europe.
    CACHE             0 fetches anew on every call (default 1: an answer is kept in memory for
                      a while)

Everything else below is a plain constant with a working default.
"""
import os

PORT = int(os.environ.get("PORT", "8000"))

ALLABOLAG_PROXY = os.environ.get("ALLABOLAG_PROXY") or None


# ---- what the code reads off config: defaults for a direct run ----
ALLABOLAG_BIRTH_DATES = False
ALLABOLAG_EXIT = ALLABOLAG_PROXY      # the exit every session leaves through: your proxy, or direct
ALLABOLAG_SHAREHOLDER_NAMES = False
ALLABOLAG_UNLISTED_FIGURES = False
CACHE_ENABLED = os.environ.get("CACHE", "1").lower() not in ("0", "false", "no", "off")   # answers kept in memory for a while (cache.py)
MAX_RETRIES = 3
RETRY_BACKOFF = 2
