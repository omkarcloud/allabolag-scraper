"""Cache TTL per /allabolag/* surface (cache.py, keyed on the validated
params). The site is a register: a company's record moves when a filing
lands (accounts once a year, a board change now and then), its lists when
companies are registered or struck off, which is a daily rhythm at most.
"""
from datetime import timedelta

# One row per company: the parsed page record that details and financials
# are cut from. A new filing shows up within the day.
COMPANY_CACHE = timedelta(hours=24)
# The group tree, the workplaces and the registry events of a company:
# single calls that move with the same filings.
GROUP_CACHE = timedelta(hours=24)
OFFICES_CACHE = timedelta(hours=24)
EVENTS_CACHE = timedelta(hours=12)
# One search page of the site (its three company lists and its people):
# rankings shift with advertisers, counts with registrations.
SEARCH_CACHE = timedelta(hours=12)
# Name suggestions follow the register.
SUGGESTIONS_CACHE = timedelta(hours=24)
# The filter list: counts and rankings move with accounts and registrations.
LIST_CACHE = timedelta(hours=12)
# Bankruptcies and new companies are published through the day, newest
# first: a short life keeps page 1 current.
REGISTER_CACHE = timedelta(hours=1)
# A person's roles change with board filings.
PERSON_CACHE = timedelta(hours=24)
# The industry, SNI and place lists: reference data that changes with a
# release of the site at most.
REFERENCE_CACHE = timedelta(days=7)
