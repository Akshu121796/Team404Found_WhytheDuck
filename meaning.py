"""Matches by meaning where the words differ: what a question is after, and which other words say the same thing.

This is a small word list plus likeness of spelling, not a language model. It only speaks up for a query word
that a text does not contain, so an exact match always counts for more."""
import re
from functools import lru_cache

RELATED = 0.6  # a related word is worth this share of the word itself

_GROUPS = (
    "price cost fee charge rate tariff expense", "buy purchase acquire order", "refund reimbursement repayment",
    "limit cap maximum ceiling quota threshold", "minimum floor least", "delete remove erase discard uninstall",
    "error failure fault bug defect", "fix repair solve resolve remedy", "fast quick rapid speed", "slow delay latency lag",
    "salary wage pay compensation earnings", "employee worker staff personnel", "job employment occupation",
    "car vehicle automobile", "doctor physician clinician", "illness disease sickness disorder", "medicine drug medication",
    "lawyer attorney counsel solicitor", "law statute act legislation ordinance", "rent lease tenancy", "tenant renter lessee",
    "landlord lessor", "deposit bond", "house home dwelling residence", "company firm business corporation enterprise",
    "revenue sales turnover income", "profit surplus gain", "debt liability borrowing", "stock inventory inventories merchandise",
    "begin start commence launch", "end finish expire terminate", "increase rise grow raise", "decrease fall drop reduce decline cut",
    "ban prohibit forbid outlaw", "allow permit authorise authorize", "need require must mandatory obligatory", "help assist support aid",
    "danger hazard risk unsafe", "recall withdraw withdrawal", "leader head chief president director", "child kid minor", "old elderly senior aged",
    "sign-in login authenticate authentication signin", "password passphrase credential", "encrypt encryption cipher",
    "isolate isolation sandbox separation", "storage disk capacity", "memory ram", "duration length period time", "timeout expiry deadline",
    "build construct erect", "write author pen compose", "invent devise create", "die death dead deceased", "marry marriage wed spouse",
    "win victory won", "population inhabitants residents people", "country nation state", "city town municipality",
    "teacher instructor tutor educator", "school college academy", "test trial experiment evaluation", "result outcome finding",
)

_CURRENT = re.compile(r"\b(?:newest|latest|most recent(?:ly)?|current(?:ly)?(?! (?:assets|liabilit\w+|portion|maturit\w+|ratio|account))|today|nowadays|right now|"
                      r"up[- ]to[- ]date|this (?:week|month|year)|still|as of (?:today|now)|in force)\b", re.I)
_PAST = re.compile(r"\b(?:originally|histor(?:y|ical)|in the past|used to|formerly|back in|(?:in|during|of|from) (?:1\d|20)\d\d|FY ?\d{2,4}|"
                   r"when (?:was|did|were)|first ever)\b", re.I)
_KINDS = (("howto", re.compile(r"\bhow (?:to|do|can|should)\b|\bsteps? to\b", re.I)),
          ("reason", re.compile(r"\bwhy\b|\breasons? (?:for|why)\b|\bcauses? of\b", re.I)),
          ("definition", re.compile(r"^\s*(?:what (?:is|are) (?:an? |the )?[\w-]+(?: [\w-]+)?\??$|define\b|meaning of\b)", re.I)))
_ANSWERS = {"howto": re.compile(r"(?im)^\s*(?:step \d|\d+[.)] )|\b(?:first|then|next|finally),? \w+|\b(?:click|run|open|select|install|press|turn|add|use) (?:the|on|your|a)\b"),
            "reason": re.compile(r"\b(?:because|due to|as a result|caused by|the reason|therefore|so that)\b", re.I),
            "definition": re.compile(r"\b(?:is|are|means|refers to|is defined as) (?:an?|the|any)\b", re.I)}


def intent(query):
    """'current', 'past', 'howto', 'reason', 'definition' or 'fact'. A question about a past day is not about now."""
    query = query or ""
    if _CURRENT.search(query):
        return "current"
    if _PAST.search(query):
        return "past"
    return next((name for name, rx in _KINDS if rx.search(query)), "fact")


def answers(query_intent, text):
    """True when a passage has the shape of an answer to this kind of question."""
    rx = _ANSWERS.get(query_intent)
    return bool(rx and rx.search(text))


@lru_cache(maxsize=4)
def _table(stem):
    table = {}
    for group in _GROUPS:
        members = {stem(w) for w in re.findall(r"[a-z]+", group)}
        for w in members:
            table.setdefault(w, set()).update(members - {w})
    return table


def _pairs(word):
    return {word[i:i + 2] for i in range(len(word) - 1)}


def alike(a, b):
    """Close spellings of one word, as authenticate and authentication; numbers and short words never are."""
    if min(len(a), len(b)) < 6 or a[:5] != b[:5] or not (a + b).isalpha():
        return False
    x, y = _pairs(a), _pairs(b)
    return 2 * len(x & y) / (len(x) + len(y)) >= 0.7


def stand_in(word, vocabulary, stem):
    """The words of a text that can stand for a query word it lacks."""
    if word in vocabulary or word.isdigit():
        return set()
    return (_table(stem).get(word, set()) & vocabulary) or {w for w in vocabulary if alike(word, w)}


def coverage(want, has, stem, weight=None):
    """How much of a question a text covers, 0 to 1, counting related words in part."""
    weight = weight or {t: 1.0 for t in want}
    total = sum(weight[t] for t in want) or 1.0
    got = sum(weight[t] if t in has else RELATED * weight[t] if stand_in(t, has, stem) else 0.0 for t in want)
    return got / total
