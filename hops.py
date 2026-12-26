"""Helps a question whose evidence sits on several pages: splits the query, follows links."""
import re

_NAME = r"[A-ZÀ-ÖØ-Þ][\w.\-]*(?:['’][A-ZÀ-Þ]\w+)?"
_ENTITY = re.compile(rf"\b{_NAME}(?:(?: (?:of|the|de|du|la|van|von|for|and the))* {_NAME})*(?:['’]s\b)?")
_ASKING = {"who", "what", "which", "when", "where", "how", "why", "give", "find", "name", "identify", "start",
           "follow", "resolve", "use", "in", "on", "the", "a", "an", "is", "was", "did", "does", "for", "from",
           "as", "per", "and", "or", "if", "do", "then", "answer", "report", "read", "cite", "compare", "list"}
_BRIDGE = re.compile(r"\b(?:named (?:for|after)|(?:gave|gives|lent) (?:his|her|its|their) name|namesake|explorer|eponym\w*|architect|designe[dr]\w*|engineer|founde[dr]\w*|"
                     r"co-\w+|laureates?|author|inventor|invented|discover\w+|daughter|son|mother|father|wife|"
                     r"husband|successor|predecessor|director|composer|painter|sculptor|creator|built by)\b", re.I)


_COMPARES = re.compile(r"\b(?:separat\w+|difference|gap|between|older|younger|how old|how many (?:calendar )?years|"
                       r"both|than|same)\b", re.I)
# A full stop after an initial ("I. M. Pei") does not end a sentence.
SENTENCE = re.compile(r"(?<=[^\W_][^\W_][.!?])\s+(?=[A-Z])|(?<=[)\]\"”][.!?])\s+(?=[A-Z])|(?<=[.!?]\])\s+(?=[A-Z])|\n")


def entities(query):
    """Names in the query, in order, each with up to three words that say what is asked of it."""
    found = []
    for m in _ENTITY.finditer(query):
        parts = re.sub(r"['’]s$", "", m.group(0)).rstrip(".").split()
        while parts and parts[0].lower() in _ASKING:
            parts.pop(0)
        name = " ".join(parts)
        rest = query[m.end():]
        if len(parts) == 1 and (re.match(r" \d", rest) or (m.group(0)[-2:] in ("'s", "’s") and re.match(r" [A-Z]", rest))):
            continue  # "Form 10", or the owner in "Acme's Big Telescope"
        if len(name) < 3 or name.lower() in (n.lower() for n, _ in found):
            continue
        after = re.match(r"[^\w,;.?!]*((?:[a-z][\w-]*[ ]?){0,3})", query[m.end():])
        found.append((name, after.group(1).strip() if after else ""))
    return found


def subqueries(query, limit=3):
    """One extra search per named thing, only when the query relates two or more."""
    if not _COMPARES.search(query):
        return []
    names = entities(query)
    if len(names) < 2:
        return []
    return [f"{name} {after}".strip() for name, after in names[:limit]]


def needs_hop(query):
    return bool(_BRIDGE.search(query))


def bridge_links(page, slices, tokenize, query, limit=2):
    """Links to named things in the best passages, near the words for the relation asked about.

    slices must be ranked against the query, best first."""
    want = {t for m in _BRIDGE.findall(query) for t in tokenize(m)}
    want |= set(tokenize(query))
    relation = {t for m in _BRIDGE.findall(query) for t in tokenize(m)}
    by_text = {}
    for url, text in page.links:
        text = re.sub(r"\s+", " ", text).strip()
        if re.fullmatch(rf"{_NAME}(?: (?:[a-z]{{1,3}} )?{_NAME})+", text) and "#" not in url:
            by_text.setdefault(text, url)
    scored = []
    for depth, s in enumerate(slices[:10]):
        for sentence in SENTENCE.split(s["content"]):
            toks = set(tokenize(sentence))
            if not toks & relation:
                continue
            for text, url in by_text.items():
                at = sentence.find(text)
                if at >= 0 and not set(tokenize(text)) <= set(tokenize(query)):
                    near = min((abs(at - m.end()) for m in _BRIDGE.finditer(sentence)), default=400)
                    if near > 60:
                        continue  # merely in the same sentence
                    scored.append((len(toks & want) - near / 100 - depth / 6, text, url, sentence.strip()))
    out, seen = [], set()
    for _, text, url, sentence in sorted(scored, key=lambda x: -x[0]):
        if url not in seen:
            seen.add(url)
            out.append((url, text, sentence))
    return out[:limit]


def interleave(groups, limit=10):
    """Takes the best of every group first, so no part of the question is crowded out."""
    out, seen = [], set()
    for i in range(max((len(g) for g in groups), default=0)):
        for g in groups:
            if i < len(g) and g[i]["url"] not in seen:
                seen.add(g[i]["url"])
                out.append(g[i])
    return out[:limit]
