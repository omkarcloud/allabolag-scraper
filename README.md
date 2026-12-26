# 🚀 Allabolag Scraper

Allabolag Scraper is a **free and open-source** scraper that gets you **unlimited** detailed Allabolag data for free.

## ✨ What Can I Get?

- 🏢 **Full profiles of 2M+ Swedish companies** — org number, legal form, status, phone, website, address, industry, board, signatories and tax registrations
- 💰 **5 years of accounts, 41 figures a year** — revenue, net profit, balance sheet, key ratios, salaries, group accounts and the whole corporate group
- 🎯 **Lead lists by industry, place and size** — filter 2,084,776 companies by 712 industries, 290 municipalities, legal form, revenue, profit and staff
- 📈 **Fresh signals every day** — 265K+ new companies and 24K+ bankruptcies and liquidations a year, plus every board member, CEO and owner by name

## 🏢 Example: A Full Allabolag Company

```json
{
  "id": "2K2GXM5I5YH40",
  "org_number": "556703-7485",
  "name": "Spotify AB",
  "link": "https://www.allabolag.se/foretag/spotify-ab/stockholm/radio-tv-programbolag/2K2GXM5I5YH40",
  "status": "active",
  "company_type": "Aktiebolag",
  "registration_date": "2006-05-10",
  "main_industry": "Radio, TV-programbolag",
  "sni_codes": [{ "code": "60100", "name": "Radiosändning och distribution av ljudinspelningar" }],
  "address": { "street": "Regeringsgatan 19 5tr", "postcode": "111 53", "city": "Stockholm" },
  "latitude": 59.3309730722826,
  "longitude": 18.0681195961639,
  "is_registered_for_vat": true,
  "currency": "SEK",
  "revenue": 114518989000,
  "net_profit": 19299658000,
  "employees": 1271,
  "share_capital": 11000,
  "roles": [
    { "type": "person", "id": "10237483", "name": "Carl Peter Christian Luiga", "role": "Ordförande", "group": "board", "birth_year": 1968 },
    { "type": "company", "id": "5560535873", "name": "Ernst & Young Aktiebolag", "role": "Revisor", "group": "audit" }
  ],
  "group": { "companies_count": 28, "subsidiaries_count": 26, "parent": null },
  "trademarks": [{ "title": "Spotify", "type": "figurative", "registration_number": "385359", "expiry_date": "2036-12-08" }],
  "accounts_years": [2025, 2024, 2023, 2022, 2021]
}
```

*Trimmed for readability.*

## 🚀 Unlimited Free Allabolag Data — Get It in 60 Seconds

1️⃣ Clone and install:
```bash
git clone https://github.com/omkarcloud/allabolag-scraper
cd allabolag-scraper
python -m pip install -r requirements.txt
```

2️⃣ Start the API:
```bash
python run.py
```

Allabolag works from your own connection in Sweden, the rest of Europe and the US. No browser, no proxy.

Allabolag answers HTTP 403 "Request blocked" in some countries (India, Korea and Taiwan were refused). From there, set `ALLABOLAG_PROXY=http://user:pass@host:port` to a datacenter proxy in Europe and keep going.

3️⃣ Get your first data:
```bash
curl "http://localhost:8000/companies/details?company=556703-7485"
```

```json
{
  "id": "2K2GXM5I5YH40",
  "org_number": "556703-7485",
  "name": "Spotify AB",
  "link": "https://www.allabolag.se/foretag/spotify-ab/stockholm/radio-tv-programbolag/2K2GXM5I5YH40",
  "status": "active",
  "company_type": "Aktiebolag",
  "registration_date": "2006-05-10",
  "main_industry": "Radio, TV-programbolag",
  "address": { "street": "Regeringsgatan 19 5tr", "postcode": "111 53", "city": "Stockholm" },
  "currency": "SEK",
  "revenue": 114518989000,
  "net_profit": 19299658000,
  "employees": 1271,
  "contact_person": { "name": "Carl Peter Christian Luiga", "role": "Ordförande", "birth_year": 1968 },
  "roles_count": 8,
  "group": { "companies_count": 28, "subsidiaries_count": 26, "parent": null },
  "trademarks_count": 3,
  "accounts_years": [2025, 2024, 2023, 2022, 2021]
}
```

All 14 endpoints are now live at `http://localhost:8000`.

## 📚 Endpoints

14 endpoints cover everything you need.

| Endpoint | Path | Returns |
|---|---|---|
| Company Details | `/companies/details` | The whole company profile in one call: board, figures, contacts (website contacts: hosted API only) |
| Company Suggestions | `/companies/suggestions` | Company names as you type, with org number and address |
| Search Companies | `/companies/search` | Companies by name, org number or industry, with phones and websites (website contacts: hosted API only) |
| Filter Companies | `/companies/list` | Lead lists of 2M+ companies by industry, place, size and form |
| Bankruptcies / New Companies | `/companies/insolvencies`, `/companies/new` | Sweden's latest bankruptcies, liquidations and new registrations, newest first |
| Company Financials | `/companies/financials` | 5 years of accounts: income statement, balance sheet, key ratios |
| Company Group Structure | `/companies/network` | The parent and every subsidiary, with ownership share and country |
| Company Offices / Events | `/companies/offices`, `/companies/events` | Every workplace, plus the latest board and registry changes |
| Search People / Person Details | `/people/search`, `/people/details` | Board members and CEOs, every role they hold and where |
| Industries / Locations | `/industries/list`, `/locations/list` | Every industry, SNI code, county and municipality for the filters |

## 🔍 Exploring Parameters

The same API is hosted on Omkar Cloud, and its playground is the easiest place to try parameters and see raw responses. Once a request looks right, run it locally for **unlimited free** data.

1. [Try the endpoints in the playground](https://www.omkar.cloud/tools/allabolag-scraper/playground?utm_source=github&utm_medium=readme&utm_campaign=allabolag-scraper&utm_content=exploring-parameters). Every parameter is pre-filled, so you see real data in one click. No sign-up needed.
2. [Sign up free](https://www.omkar.cloud/auth/sign-up?redirect=/tools/allabolag-scraper/playground&utm_source=github&utm_medium=readme&utm_campaign=allabolag-scraper&utm_content=exploring-parameters-sign-up) for 1,000 calls every month, no credit card.
3. Open the **Code** tab, copy the code, replace `https://allabolag-scraper.omkar.cloud` with `http://localhost:8000` and drop the `API-Key` header. It now runs against your local API.

```python
import requests

# copied from the playground, host swapped for the local API
response = requests.get(
    "http://localhost:8000/companies/details",
    params={"company": "556703-7485"},
)
print(response.json())
```

## 💬 Have Questions? We Have Answers.

You're a developer — we know how hard completing a project can be. So we offer full support: just message us and we'll reply ✅ with a solution within 1 working day.

[![Message Us on WhatsApp about Allabolag Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/whatsapp-us.png)](https://www.omkar.cloud/l/allabolag-scraper-github-whatsapp)

[![Ask Us by Email about Allabolag Scraper](https://raw.githubusercontent.com/omkarcloud/assets/master/images/ask-on-email.png)](mailto:happy.to.help@omkar.cloud?subject=Help%20with%20Allabolag%20Scraper%20API&body=I%20need%20help%20using%20the%20Allabolag%20Scraper%20API.)

## ⚡ Popular Scrapers by Omkar Cloud

- [**Google Maps Scraper (3,100+ GitHub Stars)**](https://github.com/omkarcloud/google-maps-scraper) — type "dentists in New York", get every business as a ready-to-call lead list: phones, emails, websites & reviews. Up to 100K free leads/month.
- [**G2 Scraper**](https://www.omkar.cloud/tools/g2-scraper) — G2 product details, ratings & AI-found contacts
- [**Website Email Contact Scraper**](https://www.omkar.cloud/tools/website-email-contact-scraper) — emails, phones & socials from any website
- [**AliExpress Scraper**](https://www.omkar.cloud/tools/aliexpress-scraper-api) — live product details, SKU variants, stock & shipping
- [**Booking Scraper**](https://www.omkar.cloud/tools/booking-scraper) — Booking.com hotels: prices, ratings, rooms & amenities
- [**Etsy Scraper**](https://www.omkar.cloud/tools/etsy-scraper) — Etsy products: prices, discounts, shops & variations

## ⭐ Love It? [Star It ⭐!](https://github.com/omkarcloud/allabolag-scraper)

Star the repo ⭐ and become my star hero!

It's just 1 click, but it means the world to me.

[![Star us on GitHub](https://raw.githubusercontent.com/omkarcloud/google-maps-scraper/master/screenshots/star-us.png)](https://github.com/omkarcloud/allabolag-scraper)
