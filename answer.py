"""Builds the first slice of an outline: the few passages of a page that together answer the query.

Agents mostly open the first slice only, so it must hold the evidence, word for word, with its context.
"""
import re
from datetime import date

import ordering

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


_SPLIT = re.compile(r"(?<=[.!?;])[\"'”’)]*\s+(?=[A-Z\"'“‘(\[])")


def _near(stem):
    """Lets close word forms meet: orthodox and orthodoxy, political and politics."""
    return stem[:6]


def closest_sentence(content, stems, idf):
    """The share of the query's weight found in its best single sentence; lines wrapped by a PDF are rejoined."""
    weight = {}
    for t, v in idf.items():
        weight[_near(t)] = max(v, weight.get(_near(t), 0))
    total = sum(weight.values()) or 1.0
    text = re.sub(r"\s+", " ", content)
    return max((sum(weight[t] for t in weight.keys() & {_near(x) for x in stems(p)}) / total for p in _SPLIT.split(text) if 30 < len(p) < 900),
               default=0.0)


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


_COLUMN = {"total", "sum", "rank", "gold", "silver", "bronze", "name", "population", "state", "year", "final", "result", "overall", "round"}  # words that head columns
_PART = re.compile(r"\b(?:group|round|pool|stage|heat|day) [A-Z0-9]{1,2}\b", re.I)


def whole(title, query):
    """False for a table of one group or round, unless that is what was asked for."""
    return not _PART.search(title) or bool(_PART.search(query))


def _names_columns(line):
    cells = [c.strip() for c in line.split("|") if c.strip()]
    return len(cells) >= 3 and sum(bool(re.fullmatch(r"[$€£+−–-]?[\d.,]+%?", c)) for c in cells) < len(cells) / 2


def header_fit(content, stems, query):
    """How many of the query's words head a column of this table."""
    lines = content.splitlines()
    i = next((i for i, ln in enumerate(lines) if "|" in ln), None)
    return len(set(stems(query)) & set(stems(lines[i]))) if i is not None and _names_columns(lines[i]) else 0


def rows_for(content, stems, joined):
    """{label: line numbers} for rows whose label is in the query, in a table or a list with one cell per line."""
    lines, out = content.splitlines(), {}
    for i, line in enumerate(lines):
        if "|" in line:
            labels, size = [label for label, _ in row_labels(line)], 1
        else:
            size = 1
            while i + size < len(lines) and re.fullmatch(r"\s*(?:[\d.,%+−–-]+)\s*", lines[i + size]):
                size += 1
            labels = [line] if size > 2 else []
        for label in labels:
            toks = stems(label)
            if toks and not all(t.isdigit() or t in _COLUMN for t in toks) and f" {' '.join(toks)} " in joined:
                out.setdefault(" ".join(toks), set()).update(range(i, i + size))
    return out


def _header(content):
    """Line numbers that name the columns: up to the first line of figures."""
    lines = content.splitlines()
    if any("|" in ln for ln in lines):
        i = next(i for i, ln in enumerate(lines) if "|" in ln)
        return {i} if _names_columns(lines[i]) else set()
    first = next((i for i, ln in enumerate(lines) if re.fullmatch(r"\s*[\d-]+\s*", ln)), 0)
    keep, seen = set(), set()
    for i, ln in enumerate(lines[:min(first, 30)]):  # sort buttons repeat the column names
        name = ln.strip().lower()
        if len(name) > 1 and name not in seen and not name.startswith(("sort ", "order ")):
            seen.add(name)
            keep.add(i)
            if len(keep) > 3 and name in ("team", "country", "nation", "name", "noc"):
                break  # the last column name; what follows is the first row
    return keep


def pick_rows(ranked, stems, query):
    """For a page that is mostly one table: just the rows asked for, not the whole page."""
    joined = " " + " ".join(stems(ordering.beyond_event(query))) + " "
    groups = {}
    # In a long page about an event the table asked for may rank below its many match reports.
    for s in ranked if ordering.names_a_table(query) else ranked[:8]:
        groups.setdefault(s["title"], [])
    for s in sorted(ranked, key=lambda s: int(s["slice_id"][1:])):
        if s["title"] in groups:
            groups[s["title"]].append(s)
    best, most = [], (False, 0, False, 0, 0)
    want = set(stems(query))
    for group in groups.values():
        hits = [(s, rows_for(s["content"], stems, joined)) for s in group]
        labels = {label for _, h in hits for label in h}
        # A fact box has two columns; only a real table or list is worth cutting down.
        widest = max((ln.count("|") for s in group for ln in s["content"].splitlines()), default=0)
        # Between tables naming the same things, the one whose heading is what was asked for.
        # A table of one group or round holds only part of the figures.
        fit = max((header_fit(s["content"], stems, query) for s, h in hits if h), default=0)
        # Named columns first: a list of footnotes may repeat the same names.
        rank = (fit > 0, len(labels), whole(group[0]["title"], query), fit, len(want & set(stems(group[0]["title"]))))
        if not labels or widest == 1 or rank <= most or sum(len(s["content"].splitlines()) for s in group) < 9:
            continue
        kept = [(s, set().union(*h.values()) if h else set()) for s, h in hits]
        start = next(i for i, (_, rows) in enumerate(kept) if rows)
        if "|" not in kept[start][0]["content"]:
            start = 0
        head = _header(kept[start][0]["content"])
        if not head:  # a long table names its columns only where it begins
            start = next((i for i in range(start) if "|" in kept[i][0]["content"] and _header(kept[i][0]["content"])), start)
            head = _header(kept[start][0]["content"])
        kept[start] = (kept[start][0], kept[start][1] | head)
        parts = []
        for s, rows in kept:
            if rows:
                lines = s["content"].splitlines()
                parts.append(dict(s, content="\n".join(lines[i] for i in sorted(rows)),
                                  slice_id=s["slice_id"] + ":" + _spans(rows)))
        if len(slice_id(parts)) <= 200:
            best, most = parts, rank
    return best


def _spans(rows):
    """{3, 4, 5, 9} as '3-5,9'."""
    out = []
    for r in sorted(rows):
        if out and r == out[-1][1] + 1:
            out[-1][1] = r
        else:
            out.append([r, r])
    return ",".join(str(a) if a == b else f"{a}-{b}" for a, b in out)


def pick(ranked, stems, query, budget=BUDGET):
    """Best passage first, then the ones that add query words it lacks, then its continuation."""
    want = set(stems(query))
    # The bare header of a site says nothing about the question.
    ranked = [s for s in ranked if not (s["slice_id"] == "s0" and len(s["content"]) < 200
                                        and not want & set(stems(s["content"])))] or ranked
    chosen, used, covered = [], 0, set()

    def add(s):
        nonlocal used
        if s in chosen or used + len(s["content"]) > budget:
            return
        chosen.append(s)
        used += len(s["content"])
        covered.update(want & set(stems(s["content"])))

    # Proceedings and reports name their edition only on the first page.
    if re.search(r"\bproceedings\b", query, re.I):
        for s in ranked:
            if s["slice_id"] in ("s0", "s1") and re.search(r"\b(?:19|20)\d\d\b|\bannual\b", s["content"], re.I) and len(s["content"]) < 700:
                add(s)
    for s in ranked[:3]:
        add(s)
    if budget > BUDGET:  # a role needs several separate facts: strictly by rank, until its allowance is used
        for s in ranked[3:16]:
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
    content = "\n\n".join(texts)
    if kinds == {"table"} and all(":" in name for name in wanted_id[len(PREFIX):].split(".")):
        content = _whole_columns("\n".join(texts))  # rows picked from one table stay one table
    return {"slice_id": wanted_id, "kind": "table" if kinds == {"table"} else "section",
            "title": parts[0]["title"], "content": content,
            **{flag: any(s[flag] for s in parts) for flag in ("live", "quoted", "ugc")}}


def _whole_columns(text):
    """Drops columns that are empty in every row shown: an empty first cell makes values look one column off."""
    lines = text.split("\n")
    rows = {i: [c.strip() for c in ln.split("|")] for i, ln in enumerate(lines) if "|" in ln}
    shown = set()
    for i in list(rows):  # a table cut in two repeats its column names
        if i and tuple(rows[i]) in shown:
            del rows[i]
            lines[i] = None
        else:
            shown.add(tuple(rows[i]))
    if len(rows) < 2:
        return "\n".join(ln for ln in lines if ln is not None)
    text = "\n".join(ln for ln in lines if ln is not None)
    head, *body = rows.values()
    width = max(map(len, rows.values()))
    keep = [c for c in range(width) if any(c < len(r) and r[c] for r in body)]
    if 0 in keep or len(head) < max(map(len, body)):
        return text
    for i, r in rows.items():
        lines[i] = " | ".join(r[c] if c < len(r) else "" for c in keep).rstrip(" |")
    return "\n".join(ln for ln in lines if ln is not None)


def find_parts(slices, wanted_id):
    """The passages named by a combined ID, or [] if any is missing."""
    by_id = {s["slice_id"]: s for s in slices}
    parts = []
    for name in wanted_id[len(PREFIX):].split("."):
        n, _, keep = name.partition(":")
        s = by_id.get("s" + n)
        if s and keep:
            lines = s["content"].splitlines()
            spans = re.findall(r"(\d+)(?:-(\d+))?", keep[:200])
            rows = [i for a, b in spans for i in range(int(a), min(int(b or a) + 1, len(lines)))]
            s = dict(s, content="\n".join(lines[i] for i in rows)) if rows else None
        parts.append(s)
    return parts if all(parts) else []
