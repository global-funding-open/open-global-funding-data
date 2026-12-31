# Open Global Funding Data (OpGFD)

By SowCo. Free, open data on funding that does not have to be repaid, in six sections: grants, subsidies, vouchers, prizes, tenders and scholarships. It starts with Africa. Each listing is one JSON file. A daily GitHub workflow checks the files and publishes a website, a JSON API, a CSV file and an RSS feed. There is no server.

## Use the data

After the first deployment, these files are on the website:

| File | Use |
| --- | --- |
| `dist/active-grants.json` | JSON API with every open listing, not only grants. `category` says which kind it is. Ignore any field or list value you do not recognise, because new ones may be added. |
| `dist/active-grants.csv` | Excel and Google Sheets |
| `dist/feed.xml` | RSS |
| `schema/opportunity.schema.json` | The format of each record |

`api.html` on the website explains these files with examples, and `openapi.json` describes them for tools.

Each open listing also has its own page, `listing/<id>.html`, made by `scripts/listings.py`. `computed.page_url` holds its address. The page stays after the listing closes and then says so, so shared links keep working. `scripts/pictures.py` draws two pictures of each listing: `listing/<id>.png`, a wide one for link previews, and `listing/<id>-details.png`, a tall one to save or send. `docs/share.js` holds the share buttons for every page.

## Set up the repository

1. Make the repository public. GitHub Actions is free for public repositories, and GitHub only enforces required questions in public ones.
2. In **Settings > Pages**, set the source to **GitHub Actions**.
3. In **Settings > Actions > General**, allow GitHub Actions to create pull requests. In an organisation, allow it in the organisation's settings first.
4. Run the **Update and publish** workflow from the **Actions** tab. It also creates the issue labels.

If `main` is a protected branch, the daily workflow must be allowed to push to it.

### Turn on email alerts

1. In [Brevo](https://www.brevo.com), create two multiple-choice contact attributes: `INTERESTS` with the options Grants, Subsidies, Vouchers, Prizes, Tenders and Scholarships, and `REGION` with the options Africa, Asia, UK & Europe, America and Global.
2. Create a sign-up form with an email field and both of these fields. Choose **Double confirmation email**.
3. In the **Share** step, copy the form's address. It looks like `https://....sibforms.com/serve/...`.
4. In `config/site.json`, paste it into `brevo_form_url` and put a public address in `contact_email`.

The sign-up box appears at the next build. Sign up once yourself and check that the contact, its interests and its regions arrive in Brevo.

### Turn on the submit and report forms

1. Get a free access key from [Web3Forms](https://web3forms.com) with the address that should receive the messages. The key is meant to be public: it can only send mail to that address.
2. In `config/site.json`, paste it into `form_key`.

Until then, `docs/contribute.html` sends people to the GitHub forms. The free plan covers 250 messages a month. Messages arrive by email and change nothing on the site: check the funder's page, then fill in the GitHub grant form or edit the record.

## Work on it locally

```sh
pip install -r requirements.txt pytest
python -m pytest
python scripts/validate_and_build.py --repo owner/name
python -m http.server -d _site
```

## Add to the Resources page

Each template, registration or service is one JSON file in `data/resources/`, in the format of `schema/resource.schema.json`. Check the facts on the provider's own website and put the date in `last_verified_on`.

- Templates, spreadsheets and finished examples show on `resources.html`. The files themselves are in `docs/templates/`.
- Registrations and services show in the table on `find-help.html`, with filters. Both pages share `docs/find.js`.
- Every item also shows, or is linked, in the long guide for each type of funding in `for_types`. The six long guides are `docs/applying-for-*.html`.

`need` is one of the headings in `config/resources.json`. A heading without items is not offered as a filter, so it can wait there until there is a provider. A heading can hold any number of providers: add one file for each. If one provider belongs under several headings, list the others in `also`. `stages` says when an item helps: `before` you apply, `after` you win, or both. Items for after a win also show on `after-you-win.html`.

## Add a calculator

Each calculator is one file in `data/calculators/`, in the format of `schema/calculator.schema.json`. List the `inputs` with an example value, and the `results` with a formula such as `cost * share / 100`. A calculator with `steps` counts back from a deadline instead. It appears on `calculators.html`, on the Resources page and in the long guides.

## My tracker

`docs/tracker.html` keeps a visitor's applications in the browser's own storage, under the name `tracker`. Nothing is sent to us. A backup is a JSON file that the visitor saves and opens on another device. The papers for each funding type are in `PAPERS` at the top of its script. If the stored format ever changes, keep reading the old one: visitors have only their own copy.

## Add a short guide

Each short guide is one text file in `data/guides/`, such as `scams.md`. It starts with settings between two lines of `---`:

```
---
title: Spotting a funding scam
summary: The signs of a fake funder, and how to check before you pay.
order: 60
for_types: [grant, prize]
---

A paragraph. **Bold**, and [a link](https://example.org).

- A bullet
```

It appears on `resources.html` and in the long guide for each type in `for_types`. A lower `order` comes first. Add `stage: after` to show it on `after-you-win.html` instead. Add `own_page: true` to give a longer guide its own page. Use `## ` for a heading and `1. ` for steps. Entries with a country also make the checklists on `paperwork-by-country.html`: use `takes` for the official time and `bring` for the papers to have ready.

## Change the website

- The name, tagline, sections and topic pages are in `config/site.json`. `note` is the line under each section's tab, so update it when you cover a new region.
- `lists` in the same file makes a plain page for search engines, such as `tenders-in-africa.html`. A page appears only while it has three or more listings. `sitemap.xml` and `robots.txt` are made at each build.
- `docs/banner.png` is the preview picture that WhatsApp, LinkedIn and X show. Replace it if the name or tagline changes.
- Colours and text sizes are in `docs/style.css`.
- Files in `docs/` that start with an underscore are shared parts, such as the header.
- The allowed values for `category`, `focus_area`, `applicant_type`, `funding_type`, `led_by`, `education_level` and `eligibility_tags` are listed once, in `schema/opportunity.schema.json`. The filters read them from there. `eligibility.audited_accounts_required` is `true` or `false` only when the funder says so, and is left out otherwise. If you change one of the lists, also change it in the submission form and in `docs/index.html`, where the quick-start chips are defined. The tests check that the form matches.
- Filters and quick-start chips only appear when at least one live listing in that section matches them.
- Extra search words, such as "solar" for climate, are in `config/search-terms.json`.

## Where each kind of listing goes

| `category` | Folder | `funding_type` |
| --- | --- | --- |
| `grant` | `data/grants/` | any of the grant types |
| `subsidy` | `data/subsidies/` | Subsidies & rebates |
| `voucher` | `data/vouchers/` | Vouchers & fee waivers |
| `prize` | `data/prizes/` | Challenge prizes & awards |
| `tender` | `data/tenders/` | Public tenders & contracts |
| `scholarship` | `data/scholarships/` | Scholarships & fellowships |

Every scholarship also needs `education_level`, with each level of study it pays for.

Adding a listing never needs a code change. Add the file to its folder and the site updates by itself. Closed listings move to `data/archive/` the next day. `config/regions.json` has the countries and `config/exchange-rates.json` the currencies a record can use.

## Regular maintenance

- Review `pending/`. For a suitable candidate, write a record in `data/grants/` from the funder's page. Then delete the candidate file. Deleted candidates do not come back.
- Check the "Dead links to check" issue when it appears.
- Set `listing_state` to `active` when a paused grant reopens, and update its dates.
- Refresh `config/exchange-rates.json` every few months. It only affects size tiers and approximate dollar amounts.
- Never edit `dist/` by hand.

## Licences

Code is under the [MIT licence](LICENSE). Everything in `data/` and `dist/` is under [CC BY 4.0](data/LICENSE). Please credit "Open Global Funding Data (OpGFD) by SowCo". The SowCo logo is not covered by either licence.

Contains public sector information licensed under the Open Government Licence v3.0. Tender notices come from World Bank Procurement Notices, The World Bank, under CC BY 4.0. `credits` in `config/sources.json` keeps this list for the website.
