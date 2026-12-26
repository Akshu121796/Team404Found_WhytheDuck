"""Page dates, and how much a page's age should count for a given question."""
import re
from datetime import date

import answer
import meaning

HALF_LIFE = 270   # days after which a page is worth half as much to a question about now
UNKNOWN = 0.35    # an undated page is neither fresh nor old
WEIGHT = 0.45     # most that age can add; a page on another subject must not win by being new
CREDIBLE = 0.4    # below this trust a new date earns nothing: spam lists are "updated" every day

_JSON_DATE = re.compile(r'"(datePublished|dateModified)"\s*:\s*"([^"]{8,40})"')
_UPDATED = re.compile(r"\b(?:last\s+)?(?:updated|modified|revised|reviewed)(?:\s+on)?\s*:?\s*([^\n]{6,40})", re.I)
_POSTED = re.compile(r"\b(?:published|posted)(?:\s+on)?\s*:?\s*([^\n]{6,40})", re.I)
_IN_URL = re.compile(r"/((?:19|20)\d\d)[/-](0[1-9]|1[0-2])(?:[/-](0[1-9]|[12]\d|3[01]))?(?=[/-]|$)")
_REPLACED = re.compile(r"\b(?:superseded|replaced|obsoleted) by\b|\bthis (?:page|version|document|documentation|article|release|policy) "
                       r"(?:is|has been|was|covers|refers to) (?:an? |now )?(?:out ?dated|out of date|archived|superseded|withdrawn|obsolete|deprecated|"
                       r"no longer (?:maintained|supported|updated|current|in force)|unsupported|old(?:er)? version)", re.I)


def first_day(text):
    """The first real calendar date in a text, as a date."""
    m = re.search(r"(?<!\d)((?:19|20)\d\d)-(\d\d)-(\d\d)(?!\d)", text or "")
    if m:
        try:
            return date(int(m[1]), int(m[2]), int(m[3]))
        except ValueError:
            return None
    found = answer.dates(text or "")
    return found[0] if found else None


def iso(text):
    day = first_day(text)
    return day.isoformat() if day else None


def from_json(script):
    """(published, modified) from the structured data in a page's scripts."""
    found = {}
    for name, value in _JSON_DATE.findall(script):
        found.setdefault(name, iso(value))
    return found.get("datePublished"), found.get("dateModified")


def from_text(text):
    """(published, modified) from lines such as 'Last updated: 3 May 2031'."""
    def read(rx):
        for m in rx.finditer(text):
            days = answer.dates(m[1])
            if days and m[1].find(str(days[0].year)) < 24:
                return days[0].isoformat()
        return None
    return read(_POSTED), read(_UPDATED)


def from_url(url):
    m = _IN_URL.search(url or "")
    return f"{m[1]}-{m[2]}-{m[3] or '01'}" if m else None


def replaced(text):
    """True when a page says itself that something newer has taken its place."""
    return bool(_REPLACED.search(text))


def score(day_text, query, today=None):
    """1 for a page dated on the day asked about, halving every HALF_LIFE days. A later page is not yet known on that day."""
    day = first_day(day_text)
    asked = max(answer.dates(query), default=None) or today or date.today()
    if day is None or day > asked:
        return UNKNOWN
    return 0.5 ** ((asked - day).days / HALF_LIFE)


def bonus(day_text, trust, query, dropped=False, today=None):
    """What age adds to a result's rank. Zero unless the question is about now."""
    if meaning.intent(query) != "current":
        return 0.0
    if dropped:
        return -WEIGHT
    fresh = score(day_text, query, today)
    return WEIGHT * (fresh if trust >= CREDIBLE else min(fresh, UNKNOWN))


def too_old(day_text, max_age, today=None):
    day = first_day(day_text)
    return bool(max_age and day and ((today or date.today()) - day).days > max_age)
