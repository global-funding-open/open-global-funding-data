"""The words on a listing, and the page that each listing has of its own.

docs/index.html builds its cards in the browser and says the same things.
"""
import html
from datetime import date
from urllib.parse import quote

from common import closing_moment

REGIONS = {"global": "Worldwide", "africa": "Pan-African"}
LANGUAGES = {"en": "English", "fr": "French", "pt": "Portuguese", "ar": "Arabic", "sw": "Swahili", "es": "Spanish", "ru": "Russian",
             "fa": "Persian", "zh": "Chinese", "tr": "Turkish", "de": "German", "it": "Italian", "am": "Amharic", "so": "Somali"}
REGISTRATION = {"yes": "Must be registered", "no": "Unregistered groups can apply", "not_stated": "Not stated. Ask the funder"}
METHODS = {"online_form": "Online form", "email": "Email", "post": "Post or by hand", "phone_or_messaging": "Phone or messaging app",
           "nomination": "By nomination only", "other": "See \u201cAlso note\u201d"}
esc = html.escape


def address(listing_id):
    return f"listing/{listing_id}.html"


def picture_address(listing_id):
    return f"listing/{listing_id}.png"


def money(number, currency):
    return f"{currency} {number:,.0f}"


def amount_text(grant):
    """The amount in words. docs/index.html says the same thing on its cards."""
    funding = grant["funding"]
    low, high, currency = funding.get("amount_min"), funding.get("amount_max"), funding.get("currency")
    if funding["amount_status"] != "stated":
        if "max_percent_of_income" in funding:
            return f"Up to {funding['max_percent_of_income']}% of your yearly income"
        return funding.get("note") or ("Contract value not stated" if grant["category"] == "tender" else "Amount not stated")
    if low is None:
        text = f"Up to {money(high, currency)}"
    elif high is None:
        text = f"From {money(low, currency)}"
    else:
        text = money(low, currency) if low == high else f"{money(low, currency)} to {money(high, currency)}"
    return f"{text} {funding['note']}" if "note" in funding else text


def deadline_text(grant):
    deadline, state = grant["deadline"], grant["computed"]["status"]
    day = lambda value: f"{date.fromisoformat(value):%-d %B %Y}"
    if state == "paused":
        return "Paused for now"
    if state == "upcoming":
        return f"Opens {day(deadline['opens_on'])}"
    if deadline["type"] == "fixed":
        return f"Closes {day(deadline['closes_on'])}"
    return f"Rolling until {day(deadline['closes_on'])}" if "closes_on" in deadline else "Rolling"


def tall_address(listing_id):
    return f"listing/{listing_id}-details.png"


def picture_facts(grant, countries):
    """The details on the pictures. The most useful ones come first, because a long listing may not fit them all."""
    who = grant["eligibility"]
    registration = REGISTRATION[who["registration_required"]] if who["registration_required"] != "not_stated" and grant["category"] != "scholarship" else ""
    facts = [("Where", shortly(where(grant, countries))), ("Who can apply", ", ".join(grant["applicant_type"])), ("Level", ", ".join(grant.get("education_level", []))),
             ("Registration", registration), ("How to apply", METHODS[grant["application"]["method"]] if grant["application"]["method"] != "other" else ""),
             ("Apply in", languages(grant)), ("Good to know", who.get("note", ""))]
    return [(label, text) for label, text in facts if text]


def picture_words(grant):
    """What the picture says, for people who cannot see it."""
    return f"{grant['title']}, {grant['funder']['name']}. {amount_text(grant)}. {deadline_text(grant)}."


def about_usd(grant):
    """The rough value in US dollars, or nothing when the amount is already in dollars."""
    usd = grant["computed"]["amount_usd_max"]
    return f" (about ${float(f'{usd:.2g}'):,.0f})" if usd and grant["funding"].get("currency") != "USD" else ""


def words(text):
    text = text.replace("-", " ")
    return text[0].upper() + text[1:]


def where(grant, countries):
    place = grant["geography"]
    if "note" in place:
        return place["note"]
    named = [REGIONS.get(r) or words(r) for r in place.get("regions", [])]
    if "global" not in place.get("regions", []):
        named += [countries.get(c, c) for c in place.get("countries", [])]
    left_out = [countries.get(c, c) for c in place.get("excluded_countries", [])]
    text = ", ".join(named) + (f" (not {', '.join(left_out)})" if left_out else "")
    return f"{text} only" if len(place.get("countries", [])) == 1 and not place.get("regions") else text


def shortly(text):
    parts = text.split(", ")
    return f"{', '.join(parts[:3])} and {len(parts) - 3} more" if len(parts) > 6 and "(" not in text else text


def languages(grant):
    return ", ".join(LANGUAGES.get(code, code) for code in grant["application"]["languages"])


def badges(grant, countries):
    for_whom = [t for t in grant["eligibility_tags"] if t not in ("Women-led", "Youth-led")]
    if grant["eligibility"].get("audited_accounts_required") is False:
        for_whom.append("No audited accounts asked for")
    for_whom += [g if g.endswith("-led") else f"For {g[0].lower()}{g[1:]}" for g in grant["led_by"] if g != "Open to all"]
    rest = [*grant.get("education_level", []), *([f"Apply in {languages(grant)}"] if grant["application"]["languages"] else []), *grant["applicant_type"]]
    return ('<ul class="badges" aria-label="Where and who">' + "".join(f'<li class="key">{esc(t)}</li>' for t in [shortly(where(grant, countries)), *for_whom])
            + "".join(f"<li>{esc(t)}</li>" for t in rest) + "</ul>")


def facts(grant):
    return (f'<p class="facts"><b>{esc(amount_text(grant))}<span class="usd">{esc(about_usd(grant))}</span></b>'
            f'<span>{esc(deadline_text(grant))}</span></p>')


def first_cards(grants, countries, kind):
    """The cards that are in the home page before its script has loaded the full list."""
    return "\n".join(
        f'<li class="card"><div class="head"><div><h2><a href="{address(g["id"])}">{esc(g["title"])}</a></h2><p class="sub">{esc(g["funder"]["name"])}</p></div>{facts(g)}</div>'
        f'<p class="text">{esc(g["summary"])}</p>{badges(g, countries)}'
        f'<div class="actions"><a class="btn primary" href="{address(g["id"])}" aria-label="View details: {esc(g["title"])}">View details</a></div></li>' for g in grants)


def short_line(grant):
    return (f'<li><a href="{address(grant["id"])}">{esc(grant["title"])}</a>, {esc(grant["funder"]["name"])}. '
            f'{esc(amount_text(grant))}. {esc(deadline_text(grant))}.</li>')


def rows(grant, countries):
    who, how, funding, closes = grant["eligibility"], grant["application"], grant["funding"], grant["deadline"]
    is_grant, currency = grant["category"] == "grant", funding.get("currency")
    audited = {True: "Required", False: "Not on the funder's list of what to send"}.get(who.get("audited_accounts_required"), "Not stated. Ask the funder" if is_grant else "")
    unsaid = grant["category"] == "scholarship" or not is_grant and who["registration_required"] == "not_stated"
    found = [
        ("Where", where(grant, countries)),
        ("Who can apply", "; ".join(grant["applicant_type"])),
        ("Level of study", "; ".join(grant.get("education_level", []))),
        ("Registration", "" if unsaid else REGISTRATION[who["registration_required"]]),
        ("Apply through a registered partner", {"accepted": "Accepted", "not_accepted": "Not accepted"}.get(who["fiscal_sponsor"], "")),
        ("Audited accounts", audited),
        ("Your share of the cost", f"At least {funding['match_funding_percent']}%" if funding.get("match_funding_percent") else ""),
        ("Led by", ", ".join(grant["led_by"]) if is_grant or "Open to all" not in grant["led_by"] else ""),
        ("Years running", f"At least {who['min_years_operating']}" if who.get("min_years_operating") else ""),
        ("Yearly budget", f"Up to {money(who['max_annual_budget'], currency)}" if who.get("max_annual_budget") is not None else ""),
        ("Project budget", f"Up to {money(who['max_project_budget'], currency)}" if who.get("max_project_budget") is not None else ""),
        ("Also note", who.get("note", "")),
        ("How to apply", METHODS[how["method"]]),
        ("Closing time", f"{closes['closes_at']} ({closes['timezone'].replace('_', ' ')})" if "closes_at" in closes else ""),
        ("Languages", languages(grant) or "Not stated"),
        ("Decision", f"Within {how['decision_weeks_max']} weeks" if how.get("decision_weeks_max") else ""),
        ("Funding type", "; ".join(grant["funding_type"])),
        ("Focus area", "; ".join(grant["focus_area"])),
    ]
    return "\n".join(f"<div><dt>{name}</dt><dd>{esc(text)}</dd></div>" for name, text in found if text)


def share_place(grant, countries, link):
    """The picture and the place where docs/share.js puts the share buttons."""
    text = (f"{grant['title']}\n{grant['funder']['name']}\n\n{amount_text(grant)}{about_usd(grant)}\n{deadline_text(grant)}\n"
            f"For: {shortly(where(grant, countries))}")
    image = tall_address(grant["id"])
    return (f'<img class="shareimage" src="{image}" alt="{esc(picture_words(grant))}" width="1080" height="1350" loading="lazy">\n'
            f'<div id="sharehere" data-title="{esc(grant["title"])}" data-text="{esc(text)}" data-link="{esc(link)}" data-picture="{image}"></div>')


def alike(grant, others):
    """A few listings of the same kind that share the most places and topics with this one."""
    def score(other):
        places = set(grant["geography"].get("countries", [])) & set(other["geography"].get("countries", []))
        return len(set(grant["focus_area"]) & set(other["focus_area"])) + 2 * bool(places)
    return sorted((o for o in others if o["id"] != grant["id"] and o["computed"]["status"] == "open"), key=score, reverse=True)[:4]


def listing_page(grant, kind, countries, same_kind, base):
    own = grant["geography"].get("countries", [])
    country = own[0] if len(own) == 1 and not grant["geography"].get("regions") else ""
    official = "Read about this " + kind["one"] if grant["access"] == "nomination_only" else "Go to funder's page" if kind["category"] == "grant" else "Go to official page"
    closes = closing_moment(grant["deadline"]) if grant["deadline"]["type"] == "fixed" else None
    others = alike(grant, same_kind)
    dead = '<p class="soon">This link did not work when we last checked. Search for the funder\'s site instead.</p>\n' if grant["computed"]["dead_link"] else ""
    more = f'<h2>Other {esc(kind["many"])} to check</h2>\n<ul>\n' + "\n".join(map(short_line, others)) + "\n</ul>\n" if others else ""
    ended = (f'<p class="soon" id="ended" data-closes="{int(closes.timestamp() * 1000)}" hidden>This has now closed. '
             f'<a href="all-open-funding.html#{kind["page"]}">See the {esc(kind["many"])} that are open</a>.</p>\n') if closes else ""
    return f"""<p class="sub"><a href="all-open-funding.html#{kind["page"]}">{esc(kind["name"])}</a></p>
<h1>{esc(grant["title"])}</h1>
<p class="sub">{esc(grant["funder"]["name"])}</p>
{ended}{facts(grant)}
<p>{esc(grant["summary"])}</p>
{dead}<div class="actions"><a class="btn primary" href="{esc(grant.get("application_url") or grant["official_url"])}" target="_blank" rel="noopener">{official}</a><a class="btn" href="./#{grant["id"]}">Track or add to calendar</a></div>
<h2>Share this {esc(kind["one"])}</h2>
{share_place(grant, countries, base + address(grant["id"]))}
<h2>Before you apply</h2>
<div class="details plain-details"><dl>
{rows(grant, countries)}
</dl></div>
<p>Read the <a href="applying-for-{kind["page"]}.html">{esc(kind["one"])} guide</a>, or find <a href="find-help.html?for={kind["category"]}{f"&amp;country={country}" if country else ""}">free and paid providers{f" for {esc(countries[country])}" if country else ""}</a>.</p>
{more}<p class="note">Checked against the official page on {date.fromisoformat(grant["provenance"]["last_verified_on"]):%-d %B %Y}. Rules and dates can change, so check that page before you apply. <a href="contribute.html?listing={quote(f"{grant['title']} ({grant['id']})", safe="")}#report">Report a problem</a></p>"""


def closed_page(record, kind):
    """What a shared link shows once a listing has closed or been taken down."""
    closed = record.get("listing_state", "active") == "active" and "closes_on" in record["deadline"]
    said = f"Applications closed on {date.fromisoformat(record['deadline']['closes_on']):%-d %B %Y}." if closed else "We no longer list this."
    again = " Some funders open again each year, so their own page is worth a look." if closed else ""
    return f"""<p class="sub"><a href="all-open-funding.html#{kind["page"]}">{esc(kind["name"])}</a></p>
<h1>{esc(record["title"])}</h1>
<p class="sub">{esc(record["funder"]["name"])}</p>
<p class="soon">{said}</p>
<p><a href="{esc(record["official_url"])}" rel="noopener">Official page</a>.{again}</p>
<div class="actions"><a class="btn primary" href="all-open-funding.html#{kind["page"]}">See open {esc(kind["many"])}</a></div>"""
