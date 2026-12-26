"""Orders web results by what the pages turn out to hold. Agents read about three, so the right page must be there."""
import re
from urllib.parse import unquote, urlparse

_CITATION = re.compile(r"\b(\d{1,4}) (?:U\.? ?S\.?|F\.(?: ?[234]d| ?4th)?|S\. ?Ct\.|[A-Z][\w.]* ?[23]d) (\d{1,4})\b")
_ROWS = re.compile(r"\b(?:tables?|standings|census|rankings?|medals?|registry|row)\b", re.I)
_BIRTH = re.compile(r"\b(?:birth|born)\b", re.I)
_BORN = re.compile(r"\bborn\b[^\n]{0,90}?\b1\d{3}\b|\(\s*(?:[A-Z][a-z]+ \d+, |\d+ [A-Z][a-z]+ )?1\d{3}\s*[–-]", re.I)


def unique(results):
    """Drops a second address of the same document on the same site."""
    out, seen = [], set()
    listed = {r["url"].rstrip("/") for r in results}
    for r in results:
        p = urlparse(r["url"])
        raw = re.fullmatch(r"(.*/([^/]+))/\2\.xml", r["url"])
        if raw and {raw[1], raw[0][:-4] + ".xhtml"} & listed:
            continue  # the same list without its columns; the readable form is here too
        host = (p.hostname or "").removeprefix("www.")
        parts = [x for x in p.path.split("/") if x]
        keys = {(host, p.path.rstrip("/"), r["title"].strip().lower())}
        keys.add((host, p.path.rstrip("/"), "") if not p.query else (host, r["url"], ""))
        if parts and re.search(r"\.pdf$", parts[-1], re.I):
            keys.add((host, parts[-1].lower()))
        if not keys & seen:
            out.append(r)
        seen |= keys
    return out


def asks_for_rows(query):
    """Company filings are left out: they are too long to read while searching."""
    return bool(_ROWS.search(query)) and not re.search(r"\bbalance sheets?\b|\b10-K\b", query, re.I)


def quick_to_read(url):
    return not re.search(r"\.pdf$|/pdf/|/dl$", urlparse(url).path, re.I)


def names_a_table(query):
    """True when the question says which table it means, so other pages can be told apart."""
    return bool(re.search(r"\b(?:census|standings|medals?|rankings?)\b", query, re.I))


def table_rank(result, query):
    """For a standings or census question: official figures first, then pages that are the table asked for."""
    host = "." + (urlparse(result["url"]).hostname or "")
    if re.search(r"\bcensus\b", query, re.I):
        return 0 if re.search(r"\.(?:gov|gc|gob|gouv)(?:\.|$)", host) else 1
    asked = {w.lower() for w in re.findall(r"\b(?:standings|medals?|rankings?)\b", query, re.I)}
    named = (result["title"] + " " + urlparse(result["url"]).path).lower()
    return 0 if not asked or any(w in named for w in asked) else 1


def subject(query):
    """The event or thing a question opens with, such as '2031 Velmora Cup' or 'Harrow Gate Bridge'. '' if none."""
    m = re.match(r"(?:(?:18|19|20)\d\d )(?:[A-Z][\w-]*)(?: [A-Z][\w-]*)*(?: census)?\b"
                 r"|[A-Z][\w-]*(?: (?:of|the|de|du|la|and))*(?: (?:(?:of|the|de|du|la|and) )*[A-Z][\w-]*)+", query)
    return m[0] if m else ""


def beyond_event(query):
    """The query without a dated event's own name: in '2031 Velmoran census Orrin', 'Velmoran' is no row label."""
    thing = subject(query)
    return query[len(thing):] if thing[:4].isdigit() and names_a_table(query) and len(thing) < len(query) else query


def article_on(url, thing):
    """True when the address ends in the thing's own name, so the page is about it and not about a part of it."""
    last = [x for x in urlparse(url).path.split("/") if x][-1:]
    name = re.findall(r"[a-z0-9]+", unquote(last[0]).lower()) if last else []
    return len(name) >= 2 and name == re.findall(r"[a-z0-9]+", thing.lower())[:len(name)]


def asks_namesake(query):
    return bool(re.search(r"\bnamesakes?\b|\bnamed (?:after|for)\b|\borigin of (?:the )?name\b", query, re.I))


def asks_birth(query):
    return bool(_BIRTH.search(query))


def he_or_she(query):
    """'m' or 'f' when the question says which of several people it means."""
    if re.search(r"\b(?:male|man|husband|son|father|brother)\b", query, re.I):
        return "m"
    return "f" if re.search(r"\b(?:female|woman|wife|daughter|mother|sister)\b", query, re.I) else ""


def pronoun(text):
    he, she = len(re.findall(r"\b(?:he|his|him)\b", text, re.I)), len(re.findall(r"\b(?:she|her|hers)\b", text, re.I))
    return "" if he + she < 2 else "m" if he > she else "f"


def prize_year(url):
    m = re.search(r"/((?:18|19|20)\d\d)/", urlparse(url).path)
    return int(m[1]) if m else 9999


def states_birth(text):
    return bool(_BORN.search(text))


def is_ruling(url, query):
    """True for the opinion itself: the address carries the citation, or it is a court's own opinion file."""
    p = urlparse(url)
    if (p.hostname or "").endswith(".uscourts.gov") and re.search(r"op(?:i)?n|\.pdf$", p.path, re.I):
        return True
    party = re.match(r"\W*(?:In re )?([A-Z][\w'-]+)", query)
    if party and re.search(r"/opinion/\d+/", p.path) and party[1].lower() in p.path.lower():
        return True
    cited = _CITATION.search(query)
    return bool(cited) and bool(re.search(rf"(?<!\d){cited[1]}(?:[^/]{{0,12}}?|/(?:f[23]d/|f\.[23]d/)?)0*{cited[2]}(?!\d)", p.path))


def names_parties(url, query):
    """True when the address spells out both sides, as /ada-v-quill/ does."""
    sides = re.match(r"\W*([A-Z][\w'-]+)[^,(]*? v\. ([A-Z][\w'-]+)", query)
    path = urlparse(url).path.lower()
    return bool(sides) and bool(re.search(rf"{re.escape(sides[1].lower())}[\w-]*?-v-[\w-]*?{re.escape(sides[2].lower())}", path))


def both_sides(text, query):
    """True when a text names both parties of the case asked about."""
    sides = re.match(r"\W*([A-Z][\w'-]+)[^,(]*? v\. ([A-Z][\w'-]+)", query)
    return bool(sides) and all(re.search(rf"\b{re.escape(s)}\b", text, re.I) for s in sides.groups())


def official_file(url):
    """The government publisher lists a court ruling on a details page without its text; this is the ruling's own file."""
    p = urlparse(url)
    m = re.fullmatch(r"/app/details/(USCOURTS-[\w-]+)/?", p.path)
    return f"{p.scheme}://{p.netloc}/content/pkg/{m[1]}/pdf/{m[1]}-0.pdf" if m and (p.hostname or "").endswith(".gov") else ""


def appeal_court(query):
    """('Federal Circuit', '2005') for a query citing '(Fed. Cir. 2005)', or None."""
    m = re.search(r"\((Fed\.|D\.C\.|\d{1,2}(?:st|nd|rd|th|d)) Cir\. (\d{4})\)", query)
    return ({"Fed.": "Federal"}.get(m[1], m[1]) + " Circuit", m[2]) if m else None


def cites_case(query):
    return bool(re.search(r"\bv\. ", query) and _CITATION.search(query))


def _person(url):
    """('ada', 'quill') from an address ending in a person's name."""
    last = [x for x in urlparse(url).path.split("/") if x][-1:]
    words = re.findall(r"[^\W\d_]+", re.sub(r"\(.*?\)|%28.*?%29|\.\w{2,4}$", "", last[0])) if last else []
    return (words[0].lower(), words[-1].lower()) if 2 <= len(words) <= 4 and all(w[0].isupper() for w in words) else None


def one_per_relative(results):
    """When a family's pages crowd the results, shows each member once before showing anyone again."""
    people = [_person(r["url"]) for r in results]
    for family in {p[1] for p in people if p}:
        if len({p for p in people if p and p[1] == family}) >= 3:
            seen, first, again = set(), [], []
            for r, p in zip(results, people):
                (again if p in seen else first).append(r)
                if p:
                    seen.add(p)
            return first + again
    return results


def eldest_first(results, text, query):
    """'The original designer' or 'the father' of a family that shares a trade is its eldest member."""
    if not re.search(r"\b(?:original|father|elder|senior)\b", query, re.I):
        return results
    people = [_person(r["url"]) for r in results]
    names = [p[1] for p in people if p]
    born = {}
    for r, p in zip(results, people):
        m = _BORN.search(text.get(r["url"], ""))
        year = re.search(r"1\d{3}", m[0]) if m else None
        if p and names.count(p[1]) >= 2 and year:
            born[r["url"]] = int(year[0])
    places = [i for i, r in enumerate(results) if r["url"] in born]
    out = list(results)
    for i, r in zip(places, sorted((results[i] for i in places), key=lambda r: born[r["url"]])):
        out[i] = r
    return out


def siblings(url, links):
    """Pages with the same address apart from one part, such as the other winners of one prize."""
    here, out = urlparse(url), []
    parts = here.path.strip("/").split("/")
    for u, _ in links:
        p = urlparse(u)
        other = p.path.strip("/").split("/")
        if p.hostname == here.hostname and len(other) == len(parts) >= 3 and not p.query:
            differ = [i for i, (a, b) in enumerate(zip(parts, other)) if a != b]
            if len(differ) == 1 and 0 < differ[0] < len(parts) - 1 and not parts[differ[0]].isdigit() and u not in out:
                out.append(u.split("#")[0])
    return out
