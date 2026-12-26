"""Checks a claim against the page it cites and says whether the page states it.

The check compares words, names, figures, dates and negation in one passage. It does not reason, so it is strict:
anything short of a clear statement comes back as 'weak' or 'unsupported' rather than 'supported'."""
import re
from datetime import date

import answer
import evidence
import meaning

SUPPORTED, WEAK, CONTRADICTED, UNSUPPORTED, UNCITED = "supported", "weak", "contradicted", "unsupported", "uncited"

_NUMBER = re.compile(r"(?<![\w.])[$€£]?(\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)(?:\s*(%|percent|thousand|million|billion|trillion|bn|[kKmM](?![A-Za-z])))?")
_SCALE = {"thousand": 1e3, "k": 1e3, "million": 1e6, "m": 1e6, "billion": 1e9, "bn": 1e9, "trillion": 1e12}
_IN_UNITS = re.compile(r"\bin (thousands|millions|billions)\b", re.I)
_MONTH_NAMES = ("January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December")
_FILLER = {"has", "had", "have", "was", "were", "been", "be", "did", "its", "their", "his", "her", "thousand", "million", "billion", "trillion",
           "percent", "about", "around", "approximately", "in", "on", "of", "to", "at", "by", "is", "it", "as", "an", "or"}
_NOT = re.compile(r"\b(?:not|no|never|none|neither|nor|cannot|without|nobody|nothing)\b|n['’]t\b", re.I)
_HEDGE = re.compile(r"\b(?:may|might|could|reportedly|allegedly|rumou?r\w*|unconfirmed|claims? that|is said to|expected to|plans? to|proposed)\b", re.I)
_NAME = re.compile(r"(?<![.!?] )(?<!^)\b[A-Z][\w-]{2,}")
_SENTENCES = re.compile(r"(?<=[^\W_][^\W_][.!?])[\"”’)]*\s+(?=[A-Z\"“])|(?<=\d[.!?])\s+(?=[A-Z])|\n")
_LINK = re.compile(r"\[([^\]]*)\]\((https?://[^\s)]+)\)|<?(https?://[^\s<>\])]+)>?")
_OPPOSITE = (("increase", "decrease"), ("rise", "fall"), ("rose", "fell"), ("allow", "ban"), ("legal", "illegal"), ("before", "after"),
             ("maximum", "minimum"), ("largest", "smallest"), ("highest", "lowest"), ("won", "lost"), ("higher", "lower"), ("more", "less"))


# Unlike the dates that rank news, a claim may be about any century.
_DATES = ((re.compile(r"\b(\d{4})-(\d\d)-(\d\d)(?!\d)"), "ymd"),
          (re.compile(rf"\b{answer._MON} (\d{{1,2}})(?:st|nd|rd|th)?,? (\d{{4}})\b", re.I), "mdy"),
          (re.compile(rf"\b(\d{{1,2}})(?:st|nd|rd|th)?(?: of)? {answer._MON},? (\d{{4}})\b", re.I), "dmy"))


def _dates(text):
    found = []
    for rx, order in _DATES:
        for m in rx.finditer(text):
            part = dict(zip(order, m.groups()))
            month = answer.MONTHS.get(part["m"][:3].lower()) or (int(part["m"]) if part["m"].isdigit() else 0)
            try:
                found.append(date(int(part["y"]), month, int(part["d"])))
            except ValueError:
                pass
    return found


def _numbers(text, scale=1.0):
    """The figures in a text, dates left out, each as a set of values it may stand for."""
    for rx, _ in _DATES:
        text = rx.sub(" ", text)
    out = []
    for m in _NUMBER.finditer(text):
        value, unit = float(m[1].replace(",", "")), (m[2] or "").lower()
        percent = unit in ("%", "percent")
        written = value * _SCALE.get(unit, 1.0)
        out.append((round(written, 6), percent, {round(written, 6), round(value * scale, 6)} if not percent and not unit else {round(written, 6)}))
    return out


def _is_year(value):
    return 1500 <= value <= 2100 and value == int(value)


def _same(value, percent, others):
    return any(percent == p and value in values for _, p, values in others)


def _passages(slices):
    """(slice, passage) for every sentence, pair of sentences and table row with its column names."""
    for s in slices:
        lines = [p.strip() for p in _SENTENCES.split(s["content"]) if p and p.strip()]
        if s["kind"] == "table":
            for line in lines[1:] or lines:
                yield s, lines[0] + "\n" + line if line is not lines[0] else line, line
            continue
        for i, line in enumerate(lines):
            yield s, line, line
            if i + 1 < len(lines) and len(line) + len(lines[i + 1]) < 600:
                yield s, line + " " + lines[i + 1], line + " " + lines[i + 1]


def _flipped(claim, text):
    has = lambda w, t: re.search(rf"\b{w}\w*\b", t, re.I)
    return any((has(a, claim) and has(b, text) and not has(a, text) and not has(b, claim))
               or (has(b, claim) and has(a, text) and not has(b, text) and not has(a, claim)) for a, b in _OPPOSITE)


def check(claim, title, slices, stems, stem):
    """{'verdict', 'quote', 'slice_id', 'reason'} for one claim and one page."""
    skip = {t for w in _FILLER | (set(_MONTH_NAMES) if _dates(claim) else set()) for t in stems(w)}
    want = {t for t in stems(claim) if not t.isdigit()} - skip
    figures, days = _numbers(claim), set(_dates(claim))
    names = {t for n in _NAME.findall(claim) for t in stems(n) if not t.isdigit()} - skip
    about = set(stems(title))
    best = (-1.0, None)
    page_units = _IN_UNITS.search(" ".join(s["content"][:400] for s in slices[:3])) if slices else None
    for s, text, quote in _passages(slices):
        if s.get("live"):
            continue  # text that gives orders is evidence of nothing
        has = set(stems(text))
        near = has | set(stems(s["title"])) | about
        words = meaning.coverage(want, has, stem) if want else 1.0
        context = meaning.coverage(want, near, stem) if want else 1.0
        units = _IN_UNITS.search(s["content"]) or (page_units if s["kind"] == "table" else None)
        scale = _SCALE[units[1].lower().rstrip("s")] if units else 1.0
        others = _numbers(text, scale)
        years = {d.year for d in _dates(text + " " + s["title"])}
        lost = [f for f in figures if not _same(f[0], f[1], others) and not (_is_year(f[0]) and int(f[0]) in years)]
        there = set(_dates(text))
        lost_days = [d for d in days if d not in there]
        cover = 0.5 * words + 0.5 * context
        score = cover - 0.25 * bool(lost) - 0.25 * bool(lost_days) - 0.02 * (len(text) > 300) - 0.001 * len(text) / 100
        if score > best[0]:
            best = (score, (s, quote, cover, lost, lost_days, others, there, names - near, text))
    if best[1] is None:
        return {"verdict": UNSUPPORTED, "quote": "", "slice_id": None, "reason": "The page has no readable text."}
    s, quote, cover, lost, lost_days, others, there, unnamed, text = best[1]

    def result(verdict, reason):
        return {"verdict": verdict, "quote": re.sub(r"\s+", " ", quote)[:400] if verdict != UNSUPPORTED else "",
                "slice_id": s["slice_id"], "reason": reason}

    if cover < 0.45:
        return result(UNSUPPORTED, "No passage on the page speaks of this.")
    if unnamed and len(unnamed) > len(names) / 2:
        return result(UNSUPPORTED, "The closest passage does not name: " + ", ".join(sorted(unnamed)[:4]) + ".")
    close, whole = cover >= 0.75, cover >= 0.85
    if lost or lost_days:
        rival = [o for f in lost for o in others if o[1] == f[1] and _is_year(o[0]) == _is_year(f[0])]
        missing = ", ".join([f"{f[0]:g}" + ("%" if f[1] else "") for f in lost] + [d.isoformat() for d in lost_days])
        if whole and not unnamed and ((lost and rival) or (lost_days and there)):
            return result(CONTRADICTED, f"The closest passage gives a different figure or date than {missing}.")
        return result(WEAK if close else UNSUPPORTED, f"The page does not give {missing} for this.")
    if close and bool(_NOT.search(claim)) != bool(_NOT.search(text)):
        return result(CONTRADICTED if whole and not unnamed else WEAK, "One of the two says 'not' and the other does not.")
    if unnamed:
        return result(WEAK, "The passage does not name: " + ", ".join(sorted(unnamed)[:4]) + ".")
    if close and _flipped(claim, text):
        return result(CONTRADICTED, "The passage says the opposite.")
    if not close:
        return result(WEAK, "The passage is on the subject but does not state the whole claim.")
    if s.get("ugc"):
        return result(WEAK, "Only a user comment or review says this.")
    if s.get("quoted"):
        return result(WEAK, "The passage only quotes this as an example.")
    if _HEDGE.search(text) and not _HEDGE.search(claim):
        return result(WEAK, "The page says this only as a possibility or a report.")
    if evidence.weight(title, "") < 0:
        return result(WEAK, "The page is a ranking list, not a primary source.")
    return result(SUPPORTED, "The passage states the claim.")


_CITED = r"(?:\s*[(\[,;]*\s*\x00\d+\x00\s*[)\],;]*)+"
_BREAK = re.compile(r"((?<=[^\W_][^\W_])[.!?]|(?<=\x00)[.!?]|(?<=[)\]\d%])[.!?])(" + _CITED + r")?(?=\s+[A-Z\"“\x00]|\s*$)")


def split_answer(text):
    """[(claim, [urls])] for each sentence of a written answer. A link belongs to the sentence it stands in or follows."""
    found = []
    for line in text.splitlines():
        if line.lstrip().startswith("#"):
            continue
        kept = []

        def hide(m):
            url = m[2] or m[3]
            tail = "" if m[2] else url[len(url.rstrip(".,;:!?")):]
            kept.append(url[:len(url) - len(tail)] if tail else url)
            words = m[1] if m[2] and len(m[1].split()) > 2 else ""  # a long link text is part of the sentence
            return f"{words}\x00{len(kept) - 1}\x00{tail}"
        line = _LINK.sub(hide, re.sub(r"^\s*(?:[-*•]|\d+[.)])\s+", "", line))
        start, parts = 0, []
        for m in _BREAK.finditer(line):
            parts.append(line[start:m.end()])
            start = m.end()
        for part in parts + [line[start:]]:
            urls = [kept[int(n)] for n in re.findall(r"\x00(\d+)\x00", part)]
            claim = re.sub(r"[(\[]\s*[,;]*\s*[)\]]", "", re.sub(r"\x00\d+\x00", "", part))
            claim = re.sub(r"\s+([.,;!?])", r"\1", re.sub(r"\s+", " ", claim)).strip(" *_")
            if len(claim.split()) >= 3 and not claim.endswith("?"):
                found.append((claim, list(dict.fromkeys(urls))))
    return found
