"""Use the scraper straight from Python, no server needed.

    python main.py

Each call validates its params with the same schema the API uses (so the
defaults apply) and returns the same JSON the API does, except that a list
keeps its `pagination` block instead of next / previous links. The results
are written to output/*.json.
"""
import json
import os

from allabolag import api, schemas
from schema_fields import load_query

os.makedirs("output", exist_ok=True)


def run(schema_cls, impl, **params):
    data, error = load_query(schema_cls, {k: str(v) for k, v in params.items()})
    if error:
        raise ValueError(error)
    return impl(**data)


def save(name, data):
    path = os.path.join("output", name)
    with open(path, "w") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    print(f"saved {path}")


if __name__ == "__main__":
    # Spotify AB's full profile: org number, status, phone, address, industry, board, revenue and staff
    save("companies_details.json", run(schemas.CompanySchema, api.company_details, company='556703-7485'))

    # up to 5 companies whose name starts with "spotify", with org number and address
    save("companies_suggestions.json", run(schemas.CompaniesSuggestionsSchema, api.companies_suggestions, query='spotify'))

    # the first 25 of Sweden's 12,000+ hotel companies, with phone, email, website, revenue and CEO
    save("companies_search.json", run(schemas.CompaniesSearchSchema, api.companies_search, query='Hotell'))
