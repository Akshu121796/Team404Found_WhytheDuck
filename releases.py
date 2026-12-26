"""Finds the announcement page for 'newest release as of a day' questions, from a project's own release list."""
import re
from urllib.parse import urlparse

import answer

_ABOUT = re.compile(r"\b(?:releases?|released|versions?|series)\b", re.I)
_VERSION = re.compile(r"(?<![\d.])(\d{1,3})\.(\d{1,3})(?:\.\d{1,3})?(?![\d.]*\d)(?!-?(?:rc|beta|b\d|alpha|a\d|preview|pre|dev))", re.I)
_PLAIN = {"official", "blog", "release", "releases", "newest", "latest", "previous", "series", "stable", "first", "news",
          "initial", "date", "original", "notes", "announcement", "most", "recent", "the", "main", "conference", "log"}


def official(url, query):
    """True when the site is named after something in the query, as example.org is for 'Example 3'."""
    host = (urlparse(url).hostname or "").lower().split(".")
    if len(host) < 2:
        return False
    names = {w.lower() for w in re.findall(r"[A-Za-z][\w-]+", query)} - _PLAIN
    site = host[-2]
    if site in names:
        return True
    # Only a name may be part of a longer address: "physics" does not make a magazine the owner of a prize.
    names = {w.lower() for w in re.findall(r"\b[A-Z][\w-]+", query)} - _PLAIN
    # "National Park Service" is nps, and "Golden Gate" is goldengate.
    for run in re.findall(r"[A-Z][a-z]+(?: [A-Z][a-z]+)+", query):
        words = run.lower().split()
        names |= {a + b for a, b in zip(words, words[1:])}
        if len(words) >= 3 and "".join(w[0] for w in words[-3:]) in host[-2:-1]:
            return True
    if any(n in host[:-1] for n in names if len(n) >= 4):
        return True
    if any(len(n) >= 5 and n in site and len(site) - len(n) <= 9 for n in names):
        return True
    return any(site == n or (len(n) >= 3 and site.startswith(n) and len(site) - len(n) <= 9) for n in names)


def wanted(query):
    return answer.as_of(query) is not None and bool(_ABOUT.search(query))


def series(texts, query):
    """The (major, minor) asked for: the newest already out on the day, or the one before it."""
    day = answer.as_of(query)
    major = re.search(r"\b(\d+)\.x\b", query)
    lts = re.search(r"\bLTS\b", query)
    found, starts = {}, {}
    for text in texts:
        for line in re.split(r"\n|(?<=[.!?])\s+(?=[A-Z])", text):
            m = _VERSION.search(line) if len(line) < 400 else None
            days = answer.dates(line) if m else None
            if not days or (lts and not re.search(r"\bLTS\b", line)) or (major and m.group(1) != major.group(1)):
                continue
            key = (int(m.group(1)), int(m.group(2)))
            if m.group(0).count(".") == 1 or m.group(0).endswith(".0"):
                starts[key] = min([*days, starts.get(key, max(days))])
            if min(days) <= day:
                found.setdefault(key, line.strip())
    if not lts:  # an LTS list gives support dates, not release dates
        found = {k: v for k, v in found.items() if starts.get(k, day) <= day}
    order = sorted(found, reverse=True)
    place = 1 if re.search(r"\b(?:previous|before|prior|preceding)\b", query, re.I) else 0
    return (order[place], found[order[place]]) if len(order) > place else (None, "")


def announces(url, version):
    """True when the last part of the address names this version's first release."""
    last = [p for p in urlparse(url).path.split("/") if p][-1:]
    if last and re.search(r"\.(?:t?gz|xz|bz2|zip|exe|msi|pkg|deb|rpm|asc|txt)$", last[0], re.I):
        return False  # a download, not a page
    if last and re.search(r"(?:rc|preview|beta|alpha)[._-]?\d*\b", last[0], re.I):
        return False
    return bool(last) and bool(re.search(rf"(?<!\d)(?<!\d[._-]){version[0]}[._-]{version[1]}(?:[._-]0)?(?![._-]?\d)", last[0])
                               or re.search(rf"(?<!\d)(?<!\d[._-]){version[0]}{version[1]}(?=-released)", last[0]))


def best_links(urls, version, query):
    """Announcement pages on the project's own site, nearest to the query's wording first."""
    words = {w.lower() for w in re.findall(r"[A-Za-z]+", query)}
    fits = [u.split("#")[0] for u in urls if announces(u, version) and official(u, query)]
    return sorted(dict.fromkeys(fits), key=lambda u: -len(words & set(re.findall(r"[a-z]+", urlparse(u).path.lower()))))
