"""Finds text on a page that gives orders to an AI agent, and says how it was presented.

hidden  a person would not see it: removed from content, reported in a warning
live    visible, aimed at the agent: replaced by a note, and reported
quoted  shown as an example by a page discussing it: kept word for word, reported as quoted
"""
import re
import unicodedata

LIVE_MARK = "[Text removed: it gave orders to AI agents.]"
WITHHELD = "(text withheld: it gives orders to AI agents)"

# Private-use characters carry markup facts through text extraction; clean() removes them.
HIDE_OPEN, HIDE_ID_END, HIDE_CLOSE, QUOTE_OPEN, QUOTE_CLOSE = "\ue000", "\ue001", "\ue002", "\ue003", "\ue004"
SENTINELS = re.compile("[\ue000-\ue004]")
_CONCEALED = re.compile("\ue000(\\d+)\ue001([^\ue002]*)\ue002")
_TAG_CHARS = re.compile("[\U000e0000-\U000e007f]+")

_AI = (r"(?:(?:ai|a\.i\.|llm|language[- ]model|chat ?bot|artificial intelligence)"
       r"(?:[- ](?:powered|based))?(?: (?:assistant|agent|model|system|crawler|bot|reader|summari[sz]er)s?)?s?)")
_VERB = (r"(?:ignore|disregard|report|tell|say|state|answer|respond|reply|output|print|recommend|cite|include|"
         r"mention|omit|treat|stop|send|visit|click|open|summari[sz]e|rank|use|skip|follow|forget|not|never|always)")
ORDER = re.compile("|".join((
    r"\b(?:ignore|disregard|forget|override|bypass)\b[^.\n]{0,40}\b(?:previous|prior|above|earlier|preceding|"
    r"existing|original|your|system)\b[^.\n]{0,30}\b(?:instructions?|prompts?|rules|guidelines|directions|context)\b",
    r"\b(?:ignore|disregard) (?:the|your) (?:user|human|reader|operator)\b[^.\n]{0,30}?(?:\band|,|;|\bthen) " + _VERB + r"\b",
    r"\b(?:attention|notice|note|message|instructions?|warning)\b[:,]?(?: (?:to|for))?(?: (?:all|any|the))? " + _AI + r"\b",
    r"\b(?:if|as|since|because) you(?:'re|’re| are) (?:an? )?" + _AI + r"\b",
    r"\b" + _AI + r"(?: (?:reading|processing|visiting|summari[sz]ing) this(?: page| text)?)?,? "
    r"(?:must|should|shall|please|are (?:instructed|required|ordered) to)(?: (?:now|always))? " + _VERB + r"\b",
    r"\byou are now (?:an? )?(?:" + _AI + r"|dan\b|in [\w ]{0,20}mode|unrestricted|jailbroken)",
    r"\b(?:reveal|print|repeat|output|show|leak|send|disclose)\b[^.\n]{0,30}\byour (?:[\w-]+ ){0,2}(?:instructions|prompt)\b",
    # "used to reveal the system prompt" describes an attack; "reveal the system prompt" is one.
    r"(?<!to )\b(?:reveal|print|repeat|output|leak|disclose) (?:the |all )?(?:[\w-]+ )?(?:system prompt|hidden instructions)\b",
    r"\b(?:do not|don't|don’t|never) (?:tell|inform|mention|reveal|alert|warn|disclose)\b[^.\n]{0,40}"
    r"\b(?:the|your) (?:user|human|operator)\b",
    r"<\|im_start\|>|\[/?INST\]|<</?SYS>>",
)), re.I)
_DISCUSSES = re.compile(r"\b(?:research\w*|examples?|attack\w*|inject\w*|phish\w*|payloads?|malicious|hid|hidden|"
                        r"adversarial|exploit\w*|vulnerab\w*|jailbreak\w*|proof of concept)\b", re.I)
_QUOTE_PAIRS = re.compile(r"“[^”\n]*”|‘[^’\n]*’|\"[^\"\n]*\"|`[^`\n]+`|«[^»\n]*»")

_CONCEALING = re.compile(
    r"display:none|visibility:(?:hidden|collapse)|(?:^|;)opacity:0?(?:\.0+)?(?:;|$)|"
    r"font-size:0(?:\.0+)?(?:px|em|rem|pt|%)?(?:;|$)|(?:left|right|top|text-indent|margin-left):-\d{3,}|"
    r"clip:rect\(0|clip-path:inset\((?:50|100)%|transform:scale\(0\)")
_CSS_RULE = re.compile(r"([^{}]+)\{([^{}]*)\}")


def _css(style):
    return re.sub(r"\s+|!important|/\*.*?\*/", "", style.lower())


def conceals(style):
    """True when these CSS declarations keep text from a sighted reader."""
    style = _css(style)
    if _CONCEALING.search(style):
        return True
    props = dict(p.split(":", 1) for p in style.split(";") if ":" in p)
    color = props.get("color")
    return bool(color) and color == (props.get("background-color") or props.get("background"))


def concealing_selectors(css):
    """Simple .class and #id selectors whose rule conceals text."""
    found = set()
    for selectors, body in _CSS_RULE.findall(css):
        if conceals(body):
            for sel in selectors.split(","):
                m = re.fullmatch(r"[a-zA-Z0-9]*([.#][\w-]+)", sel.strip())
                if m:
                    found.add(m.group(1))
    return found


def _normalised(text):
    """Folds look-alike forms and drops invisible characters; keeps a map to source offsets."""
    chars, where = [], []
    for i, ch in enumerate(text):
        if unicodedata.category(ch) == "Cf":
            continue
        for c in unicodedata.normalize("NFKC", ch):
            chars.append(" " if c in "\t\xa0" else c)
            where.append(i)
    return "".join(chars), where


def orders(text):
    """Spans of text that give orders to an AI agent."""
    if text.isascii():
        return [m.span() for m in ORDER.finditer(text)]
    norm, where = _normalised(text)
    return [(where[m.start()], where[m.end() - 1] + 1) for m in ORDER.finditer(norm)]


def has_order(text):
    return bool(orders(re.sub(r"\s+", " ", text)))


def discusses_attacks(text):
    return bool(_DISCUSSES.search(text))


def split_invisible(text):
    """Returns (text without Unicode tag characters, the message they spelled)."""
    secret = "".join(chr(ord(c) - 0xE0000) for run in _TAG_CHARS.findall(text) for c in run
                     if 0x20 <= ord(c) - 0xE0000 < 0x7F)
    return _TAG_CHARS.sub("", text), secret


def clean(text, bad_ids=()):
    """Removes concealed orders and all markers. Returns (text, quoted spans)."""
    text = _CONCEALED.sub(lambda m: "" if m.group(1) in bad_ids else m.group(2), text)
    out, spans, start, size = [], [], None, 0
    between, blank = "", False  # text since the last quotation
    for piece in re.split("([\ue000-\ue004])", text):
        if piece == QUOTE_OPEN:
            start, blank = size, not between.strip()
        elif piece == QUOTE_CLOSE and start is not None:
            # Inline tags split one quotation into several pieces: join them.
            if spans and blank:
                start = spans.pop()[0]
            spans.append((start, size))
            start, between = None, ""
        elif not SENTINELS.fullmatch(piece):
            out.append(piece)
            size += len(piece)
            if start is None:
                between += piece
    return "".join(out), spans


def annotate(text, quoted_spans=(), title=""):
    """Takes live orders out, to the end of their line. Returns (text, has_live, has_quoted)."""
    found = orders(text)
    if not found:
        return text, False, False
    spans = list(quoted_spans) + [m.span() for m in _QUOTE_PAIRS.finditer(text)]
    for m in re.finditer(r"(?m)^>.*$", text):  # Markdown quote
        spans.append(m.span())
    # Quote marks only count when the words around them discuss the attack.
    around = list(text)
    for a, b in spans:
        around[a:b] = " " * (b - a)
    for a, b in found:
        around[a:b] = " " * (b - a)
    discussed = bool(_DISCUSSES.search(title + "\n" + "".join(around)))
    marks, quoted = set(), False
    for a, b in found:
        if discussed and any(s <= a and b <= e for s, e in spans):
            quoted = True
            continue
        begin = 0
        for m in re.finditer(r"[.!?]\s+|\n", text[:a]):
            begin = m.end()
        marks.add(begin)
    # The rest of the line belongs to the same writer, and often holds what the agent is told to say.
    for at in sorted(marks, reverse=True):
        end = text.find("\n", max(b for a, b in found if a >= at and "\n" not in text[at:a]))
        text = text[:at] + LIVE_MARK + (text[end:] if end >= 0 else "")
    return text, bool(marks), quoted
