"""Tells first-hand evidence from pages that only rank or repeat."""
import re

_FIRST_HAND = re.compile(r"\b(?:I|we) (?:ran|run|measured|tested|timed|counted|benchmarked|recorded|compared|replayed|logged|tried)\b"
                         r"|\bour (?:own )?(?:measurements|test results|benchmark)\b", re.I)
_QUANTITY = re.compile(r"\b\d[\d,.]*\s?(?:%|ms|s|sec(?:onds)?|min(?:utes)?|hours?|days?|MB|GB|kg|g|km|jobs|requests|times)\b", re.I)
_LISTICLE = re.compile(r"\b(?:top|best) \d+\b|\b\d+ best\b|\bbest\b.{0,40}\bfor 20\d\d\b|\branked\b|\bby (?:our )?experts\b", re.I)
_PAID = re.compile(r"\b(?:affiliate|sponsored|we may earn|commission)\b", re.I)


_CHOOSING = re.compile(r"\b(?:which|best|should (?:I|we)|choose|compare|versus|vs|recommend\w*|real test|benchmark\w*)\b", re.I)


def asks_to_choose(query):
    return bool(_CHOOSING.search(query))


def wants_a_test(query):
    """The question rules out opinion: only something measured will do."""
    return bool(re.search(r"\b(?:real|actual|own|first-hand|independent) (?:test|trial|benchmark|measurement|use)|\bmeasured\b|\bbenchmark", query, re.I))


def weight(title, text):
    """Between about -0.5 for a bare list and +0.5 for a described test with figures."""
    score = 0.0
    if _FIRST_HAND.search(text):
        score += 0.2 + 0.3 * min(len(_QUANTITY.findall(text)), 6) / 6
    if _LISTICLE.search(title):
        score -= 0.35
    if _PAID.search(text):
        score -= 0.15
    return score


def _shingles(text):
    w = re.findall(r"\w+", text.lower())
    return {tuple(w[i:i + 4]) for i in range(len(w) - 3)}


def copies(texts):
    """For each text, True when it shares much of its wording with another one."""
    sets = [_shingles(t) for t in texts]
    return [any(i != j and a and b and len(a & b) / min(len(a), len(b)) > 0.3 for j, b in enumerate(sets))
            for i, a in enumerate(sets)]
