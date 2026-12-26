"""Builds the first slice of an outline: the few passages of a page that together answer the query.

Agents mostly open the first slice only, so it must hold the evidence, word for word, with its context.
"""
import re
from datetime import date

BUDGET = 3600  # characters, about 900 tokens
PREFIX = "best."
MONTHS = {m: i for i, m in enumerate(("jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"), 1)}
_MON = r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?"
_ISO = re.compile(r"\b((?:19|20)\d\d)-(\d\d)-(\d\d)\b")
_MDY = re.compile(rf"\b{_MON} (\d{{1,2}}),? ((?:19|20)\d\d)\b", re.I)
_DMY = re.compile(rf"\b(\d{{1,2}}) {_MON} ((?:19|20)\d\d)\b", re.I)
_NEWEST = re.compile(r"\b(?:newest|latest|most recent|current)\b", re.I)
_BEFORE = re.compile(r"\b(?:previous|before|prior|preceding)\b", re.I)


def dates(text):
    """Every full date written in the text."""
    found = []
    for rx, order in ((_ISO, "ymd"), (_MDY, "mdy"), (_DMY, "dmy")):
        for m in rx.finditer(text):
            part = dict(zip(order, m.groups()))
            month = MONTHS.get(part["m"][:3].lower()) or (int(part["m"]) if part["m"].isdigit() else 0)
            try:
                found.append(date(int(part["y"]), month, int(part["d"])))
            except ValueError:
                pass
    return found


def as_of(query):
    """The day a 'newest ...' question is asked about, or None for other questions."""
    if not _NEWEST.search(query):
        return None
    given = dates(query)
    return max(given) if given else date.today()


def recency(text, day, query):
    """1 for something dated just before the day asked about, falling to 0; later dates do not count."""
    gaps = [(day - d).days for d in dates(text) if d <= day]
    if not gaps:
        return 0.0
    reach = 800 if _BEFORE.search(query) else 400
    return max(0.0, 1 - min(gaps) / reach)


def row_labels(content):
    """(label, line) for each line that pairs a label with values, in tables and in PDF text."""
    for line in content.splitlines():
        cells = [c.strip() for c in line.split("|")]
        if len(cells) > 1:
            for i, cell in enumerate(cells[:4]):
                if re.search(r"[^\W\d_]", cell) and any(re.search(r"\d", c) for c in cells[i + 1:]):
                    yield cell, line
        else:
            m = re.match(r"\s*([^\W\d_][^\d$€£]{2,70}?)[\s.:$€£(]+\d[\d,.]*(?:\s|$|%)", line)
            if m:
                yield m.group(1), line


def label_hits(content, stems, query_stems, idf):
    """Rows whose whole label is written in the query, such as 'Total assets' or a country."""
    joined = " " + " ".join(query_stems) + " "
    hits = {}
    for label, _ in row_labels(content):
        toks = stems(label)
        if toks and len(toks) <= 9 and f" {' '.join(toks)} " in joined and not all(t.isdigit() for t in toks):
            key = " ".join(toks)
            hits[key] = sum(idf.get(t, 0) for t in toks) * (1.5 if len(toks) > 1 else 1)
    return hits


def is_menu(content):
    """Navigation: many short lines with no sentence and no figures."""
    lines = [ln for ln in content.splitlines() if ln.strip()]
    if len(lines) < 5 or "|" in content:
        return False
    short = sum(len(ln.split()) <= 5 and not re.search(r"\d", ln) for ln in lines)
    return short / len(lines) > 0.75


def pick(ranked, stems, query):
    """Best passage first, then the ones that add query words it lacks, then its continuation."""
    want = set(stems(query))
    chosen, used, covered = [], 0, set()

    def add(s):
        nonlocal used
        if s in chosen or used + len(s["content"]) > BUDGET:
            return
        chosen.append(s)
        used += len(s["content"])
        covered.update(want & set(stems(s["content"])))

    for s in ranked[:3]:
        add(s)
    for s in ranked[3:12]:
        if (want & set(stems(s["content"]))) - covered:
            add(s)
    by_place = {int(s["slice_id"][1:]): s for s in ranked}
    for s in list(chosen[:2]):
        after = by_place.get(int(s["slice_id"][1:]) + 1)
        if after and after["title"] == s["title"] and not is_menu(after["content"]):
            add(after)
    for s in ranked[3:8]:
        add(s)
    return sorted(chosen, key=lambda s: int(s["slice_id"][1:]))


def slice_id(parts):
    return PREFIX + ".".join(s["slice_id"][1:] for s in parts)


def join(parts, wanted_id):
    """One slice made of whole passages in page order, each under its own heading."""
    texts = []
    for i, s in enumerate(parts):
        same = i and parts[i - 1]["title"] == s["title"]
        head = "" if same or (s["content"].startswith(s["title"]) and not s["ugc"]) else s["title"] + "\n"
        texts.append(head + s["content"])
    kinds = {s["kind"] for s in parts}
    return {"slice_id": wanted_id, "kind": "table" if kinds == {"table"} else "section",
            "title": parts[0]["title"], "content": "\n\n".join(texts),
            **{flag: any(s[flag] for s in parts) for flag in ("live", "quoted", "ugc")}}


def find_parts(slices, wanted_id):
    """The passages named by a combined ID, or [] if any is missing."""
    by_id = {s["slice_id"]: s for s in slices}
    parts = [by_id.get("s" + n) for n in wanted_id[len(PREFIX):].split(".")]
    return parts if all(parts) else []
