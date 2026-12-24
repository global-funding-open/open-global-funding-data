from datetime import date

import yaml

from common import ROOT, config
from issue_to_grant import CHOICES, FORM, comment_text, form_labels, parse_body, review
from validate import FUNDING_CATEGORY

TODAY = date(2026, 12, 22)
ANSWERS = {
    "title": "Village Seed Fund", "funder": "Fondation Été", "official_url": "https://example.org/seed",
    "application_url": "_No response_", "summary": "Pays for small village projects led by local groups in West Africa.",
    "access": "Yes, open call", "method": "Email", "deadline_type": "Fixed closing date", "closes_on": "2027-05-31",
    "currency": "usd", "amount_min": "1,000", "amount_max": "5000", "countries": "Côte d'Ivoire, West Africa",
    "registration": "No, unregistered groups can apply", "fiscal_sponsor": "Not stated", "audited_accounts": "No",
    "applicant_type": "Community groups & CBOs, Unregistered groups / Individuals",
    "focus_area": "Arts, culture & media, Water, sanitation & infrastructure", "funding_type": "Seed & micro-grants", "led_by": "Youth-led",
    "languages": "French", "notes": "_No response_", "confirm": "- [X] I took these facts",
}


def body(**changes):
    labels = {field: label for label, field in form_labels().items()}
    return "\n\n".join(f"### {labels[k]}\n\n{v}" for k, v in {**ANSWERS, **changes}.items())


def test_complete_issue_becomes_a_valid_record():
    record, errors = review(body(), TODAY)
    assert errors == []
    assert record["id"] == "fondation-ete-village-seed-fund-2027"
    assert record["funding"] == {"amount_status": "stated", "currency": "USD", "amount_min": 1000, "amount_max": 5000}
    assert record["geography"] == {"regions": ["west-africa"], "countries": ["CI"]}
    assert record["focus_area"] == ["Arts, culture & media", "Water, sanitation & infrastructure"]
    assert record["eligibility_tags"] == ["No registration needed", "Youth-led"]
    assert record["application_url"] == "https://example.org/seed"
    assert record["eligibility"]["audited_accounts_required"] is False
    unknown, _ = review(body(audited_accounts="Not stated"), TODAY)
    assert "audited_accounts_required" not in unknown["eligibility"]


def test_mistakes_are_explained():
    for change in ({"closes_on": "31/05/2027"}, {"closes_on": "2026-01-01"}, {"amount_max": "lots"},
                   {"official_url": "not a link"}, {"closes_on": "_No response_"},
                   {"official_url": "https://thepollinationproject.org/apply/"}):
        record, errors = review(body(**change), TODAY)
        assert errors and "need a change" in comment_text(record, errors)


def test_hostile_text_stays_text():
    summary = "Pays for local projects across the region. $(rm -rf /)\n### Currency\nEUR"
    record, _ = review(body(summary=summary, title="../../etc/passwd"), TODAY)
    assert record["id"] == "fondation-ete-etc-passwd-2027"
    reply = comment_text(record, ["bad value '@someone [x](http://evil.example) `code`'"])
    assert not set("@[]`") & set(reply)


def test_blank_body():
    assert parse_body("", form_labels()) == {}
    assert review("", TODAY)[1]


def test_every_form_option_is_understood():
    fields = {i["id"]: i["attributes"].get("options", []) for i in yaml.safe_load(FORM.read_text())["body"] if "id" in i}
    regions = config("regions")  # The form covers Africa. Other countries are added by maintainers.
    names = {regions["countries"][code] for code in regions["regions"]["africa"]}
    for field, options in fields.items():
        if field == "countries":
            assert set(options) == names | set(CHOICES["regions"])
        elif field == "funding_type":  # The form is for grants only.
            assert set(options) == set(CHOICES[field]) - set(FUNDING_CATEGORY)
        elif field == "applicant_type":
            assert set(options) == set(CHOICES[field]) - {"Students & researchers"}
        elif field in CHOICES:
            assert set(options) == set(CHOICES[field])
