# Add or correct a listing

**Without a GitHub account:** use the **Submit** and **Report a mistake** buttons on the website.

**With a GitHub account:** open a new issue and choose **Submit a grant** (grants only) or **Report a problem with a listing**. A script checks your answers and replies. A maintainer then compares them with the funder's page.

**With Git:** add a file to the folder for its category, such as `data/prizes/`, run `python scripts/validate.py`, and open a pull request. The file name must match the `id`.

## Rules for every record

1. Take facts from the funder's own page. Do not use grant listing sites or UN procurement portals as the source.
2. Write the summary in your own words. Do not copy the funder's text.
3. If the funder does not state something, use `not_stated`. Do not guess.
4. Pick `focus_area`, `applicant_type`, `funding_type`, `led_by` and `eligibility_tags` from the values in `schema/opportunity.schema.json`. The checks reject anything else, and badges that contradict the record.
5. Never change or reuse an `id`. Shared links and saved grants depend on it.
6. Give each yearly round its own file, with the year at the end of the `id` and the same `series_id`.

## For maintainers

- Add the `accepted` label to turn a submission into a pull request. By adding it, you confirm that you checked the funder's page today.
- GitHub asks you to approve the checks on that pull request before they run.
