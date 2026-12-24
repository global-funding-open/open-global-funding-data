from datetime import date, datetime, timezone

import pytest

from archive import archive_closed
from common import allowed_values, config, expand_countries, load_records, size_info, status, write_json
from validate import check_record, load_settings, schema_validator, validate_all

TODAY = date(2026, 12, 22)


def problems(record):
    return check_record(record, schema_validator(), load_settings(), TODAY)


def test_every_published_record_is_valid():
    assert validate_all()[1] == []


def test_valid_record_passes(make):
    assert problems(make()) == []


@pytest.mark.parametrize("change", [
    {"deadline": {"type": "fixed"}},
    {"deadline": {"type": "fixed", "closes_on": "2027-02-30"}},
    {"deadline": {"type": "fixed", "opens_on": "2027-05-01", "closes_on": "2027-04-01"}},
    {"deadline": {"type": "fixed", "closes_on": "2027-04-01", "closes_at": "12:00", "timezone": "Africa/Atlantis"}},
    {"application_url": None},
    {"access": "nomination_only"},
    {"official_url": "javascript:alert(1)"},
    {"official_url": "https://www2.fundsforngos.org/some-grant/"},
    {"funding": {"amount_status": "stated", "currency": "USD"}},
    {"funding": {"amount_status": "stated", "currency": "USD", "amount_min": 10, "amount_max": 5}},
    {"funding": {"amount_status": "stated", "currency": "XXX", "amount_max": 5}},
    {"funding": {"amount_status": "not_stated"}},  # the budget limits then have no currency
    {"geography": {"regions": ["atlantis"]}},
    {"geography": {"countries": ["KE"], "excluded_countries": ["KE"]}},
    {"geography": {"countries": ["QQ"]}},
    {"summary": "Too short"},
    {"deadlne": {}},
    {"category": "loan"},
    {"focus_area": ["Gender"]},
    {"focus_area": []},
    {"applicant_type": "Social enterprises"},
    {"funding_type": ["Vouchers & fee waivers"]},
    {"led_by": ["Open to all", "Youth-led"]},
    {"eligibility_tags": ["Women-led"]},
    {"eligibility_tags": ["Registration required"]},
    {"eligibility_tags": ["Best grant ever"]},
])
def test_broken_records_are_rejected(make, change):
    assert problems(make(**change))


def test_every_category_is_supported(make):
    for category, kind in (("grant", "Core & unrestricted funding"), ("subsidy", "Subsidies & rebates"),
                           ("voucher", "Vouchers & fee waivers"), ("prize", "Challenge prizes & awards"),
                           ("tender", "Public tenders & contracts"), ("scholarship", "Scholarships & fellowships")):
        level = {"education_level": ["Master's degree"]} if category == "scholarship" else {}
        assert problems(make(category=category, funding_type=[kind], **level)) == []


def test_scholarships_are_not_for_startups(make):
    found = problems(make(category="scholarship", funding_type=["Scholarships & fellowships"],
                          applicant_type=["Startups & Early-stage ventures"]))
    assert any("not startups" in problem for problem in found)


def test_only_scholarships_have_a_level_of_study(make):
    study = {"category": "scholarship", "funding_type": ["Scholarships & fellowships"], "applicant_type": ["Students & researchers"], "eligibility_tags": []}
    assert problems(make(**study, education_level=["Master's degree"])) == []
    assert any("education_level" in problem for problem in problems(make(**study)))
    assert any("education_level" in problem for problem in problems(make(education_level=["Master's degree"])))


def test_each_category_has_its_own_folder(repo, make):
    prize = make(id="a-prize", category="prize", funding_type=["Challenge prizes & awards"])
    write_json(repo / "data/prizes/a-prize.json", prize)
    assert validate_all(repo, TODAY) == (1, [])
    (repo / "data/prizes/a-prize.json").rename(repo / "data/grants/a-prize.json")
    assert "belongs in data/prizes/" in " ".join(validate_all(repo, TODAY)[1])


def test_search_terms_use_real_categories():
    known = {v for f in ("focus_area", "applicant_type", "funding_type", "led_by", "education_level") for v in allowed_values(f)}
    assert set(config("search-terms")) <= known


def test_id_must_match_file_name_and_be_unique(repo, make):
    write_json(repo / "data/grants/wrong-name.json", make())
    write_json(repo / "data/archive/2025/wrong-name.json", make())
    found = " ".join(validate_all(repo, TODAY)[1])
    assert "must match the file name" in found and "already used" in found


@pytest.mark.parametrize("deadline, state, expected", [
    ({"type": "rolling"}, "active", "open"),
    ({"type": "rolling"}, "paused", "paused"),
    ({"type": "rolling", "closes_on": "2026-11-30"}, "active", "paused"),
    ({"type": "rolling", "opens_on": "2027-01-01"}, "active", "upcoming"),
    ({"type": "fixed", "closes_on": "2026-12-22"}, "active", "open"),
    ({"type": "fixed", "closes_on": "2026-12-21"}, "active", "closed"),
    ({"type": "fixed", "closes_on": "2026-12-22", "closes_at": "13:30", "timezone": "Africa/Lagos"}, "active", "open"),
    ({"type": "fixed", "closes_on": "2026-12-22", "closes_at": "12:30", "timezone": "Africa/Lagos"}, "active", "closed"),
])
def test_status(make, now, deadline, state, expected):
    assert status(make(deadline=deadline, listing_state=state), now) == expected


def test_only_closed_fixed_grants_are_archived(repo, make):
    write_json(repo / "data/grants/fixed-old.json", make(id="fixed-old", deadline={"type": "fixed", "closes_on": "2026-12-01"}))
    write_json(repo / "data/grants/rolling-old.json", make(id="rolling-old", deadline={"type": "rolling", "closes_on": "2026-12-01"}))
    write_json(repo / "data/tenders/tender-old.json", make(id="tender-old", deadline={"type": "fixed", "closes_on": "2026-12-01"}))
    assert archive_closed(repo, datetime(2027, 1, 5, tzinfo=timezone.utc)) == ["fixed-old", "tender-old"]
    assert (repo / "data/archive/2026/fixed-old.json").exists() and (repo / "data/archive/2026/tender-old.json").exists()
    assert len(load_records(repo / "data/grants")) == 1


@pytest.mark.parametrize("funding, tiers", [
    ({"amount_max": 4999}, ["micro"]),
    ({"amount_max": 5000}, ["small"]),
    ({"amount_max": 25000}, ["small"]),
    ({"amount_max": 25001}, ["large"]),
    ({"amount_min": 1000, "amount_max": 30000}, ["micro", "small", "large"]),
    ({"amount_min": 6000}, ["small", "large"]),
])
def test_size_tiers(funding, tiers):
    funding = {"amount_status": "stated", "currency": "USD", **funding}
    assert size_info(funding, config("exchange-rates"))["size_tiers"] == tiers


def test_region_expands_and_drops_excluded_countries():
    codes, is_global = expand_countries({"regions": ["africa"], "excluded_countries": ["SD"]}, config("regions"))
    assert len(codes) == 53 and "SD" not in codes and not is_global
