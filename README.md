# Open Global Funding Data (OpGFD)

By SowCo. Free, open data on funding that does not have to be repaid, starting with grants for African grassroots groups and community organisations. Each grant is one JSON file. A daily GitHub workflow checks the files and publishes a website, a JSON API, a CSV file and an RSS feed. There is no server.

## Use the data

After the first deployment, these files are on the website:

| File | Use |
| --- | --- |
| `dist/active-grants.json` | JSON API. Ignore any field or list value you do not recognise, because new ones may be added. |
| `dist/active-grants.csv` | Excel and Google Sheets |
| `dist/feed.xml` | RSS |
| `schema/opportunity.schema.json` | The format of each record |

## Set up the repository

1. Make the repository public. GitHub Actions is free for public repositories, and GitHub only enforces required questions in public ones.
2. In **Settings > Pages**, set the source to **GitHub Actions**.
3. In **Settings > Actions > General**, allow GitHub Actions to create pull requests. In an organisation, allow it in the organisation's settings first.
4. Run the **Update and publish** workflow from the **Actions** tab. It also creates the issue labels.

If `main` is a protected branch, the daily workflow must be allowed to push to it.

### Turn on email alerts

1. In [Brevo](https://www.brevo.com), create two multiple-choice contact attributes: `INTERESTS` with the options Grants, Subsidies, Vouchers, Prizes and Tenders, and `REGION` with the options Africa, Asia, UK & Europe, America and Global.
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

## Change the website

- The name, tagline, scope note and coming soon tabs are in `config/site.json`. Update `scope_note` when you add a region.
- `docs/banner.png` is the preview picture that WhatsApp, LinkedIn and X show. Replace it if the name or tagline changes.
- Colours and text sizes are in `docs/style.css`.
- Files in `docs/` that start with an underscore are shared parts, such as the header.
- The allowed values for `category`, `focus_area`, `applicant_type`, `funding_type`, `led_by` and `eligibility_tags` are listed once, in `schema/opportunity.schema.json`. The filters read them from there. `eligibility.audited_accounts_required` is `true` or `false` only when the funder says so, and is left out otherwise. If you change one of the lists, also change it in the submission form and in `docs/index.html`, where the quick-start chips are defined. The tests check that the form matches.
- Filters and quick-start chips only appear when at least one live grant matches them.
- Extra search words, such as "solar" for climate, are in `config/search-terms.json`.

## Regular maintenance

- Review `pending/`. For a suitable candidate, write a record in `data/grants/` from the funder's page. Then delete the candidate file. Deleted candidates do not come back.
- Check the "Dead links to check" issue when it appears.
- Set `listing_state` to `active` when a paused grant reopens, and update its dates.
- Refresh `config/exchange-rates.json` every few months. It only affects size tiers and approximate dollar amounts.
- Never edit `dist/` by hand.

## Licences

Code is under the [MIT licence](LICENSE). Everything in `data/` and `dist/` is under [CC BY 4.0](data/LICENSE). Please credit "Open Global Funding Data (OpGFD) by SowCo". The SowCo logo is not covered by either licence.

Contains public sector information licensed under the Open Government Licence v3.0.
