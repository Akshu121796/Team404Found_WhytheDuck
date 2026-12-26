"""What a role needs from a search. General families of work, not particular tasks."""
import re

FAMILIES = (
    (r"financ|account|budget|procure|purchas|cfo|buyer", "pricing cost free tier per month"),
    (r"secur|complian|privacy|risk|ciso|audit", "security isolation encryption patching"),
    (r"engineer|develop|architect|devops|sre|program|technical", "limits memory CPU quotas documentation"),
    (r"legal|lawyer|counsel|attorney", "terms law regulation"),
    (r"sales|market", "customers comparison use cases"),
)
# Words for a post rather than for its field; they fit any page.
_POST = {"coordinator", "planner", "official", "manager", "officer", "lead", "leader", "head", "team", "person", "owner",
         "setting", "up", "large", "small", "local", "running", "planning", "organising", "organizing", "someone", "new"}
_ALSO = (({"disaster", "relief", "emergency", "humanitarian"}, ("emergency", "disaster", "relief", "crisis")),
         ({"festival", "concert", "fair"}, ("festival", "event", "crowd")),
         ({"course", "class", "teacher", "training", "school"}, ("training", "course", "class")))
_MEETING = re.compile(r"\b(launch|production|readiness|design|architecture)[- ]review\b", re.I)


def focus(role):
    for pattern, terms in FAMILIES:
        if role and re.search(pattern, role, re.I):
            return terms
    return ""


def without_focus(query):
    """The query as it was asked, without the words added for a role."""
    for _, terms in FAMILIES:
        query = query.replace(terms, " ")
    return query


_SUBJECT = ((r"financ|account|budget|procure|purchas|cfo|buyer", r"pric|cost|billing|free.tier"),
            (r"secur|complian|privacy|risk|ciso|audit", r"secur|isolat|encrypt|harden|complian|trust|sandbox"),
            (r"engineer|develop|architect|devops|sre|program|technical", r"limit|quota|memory|cpu|config|timeout|concurren|scal"))


def on_subject(text, role):
    """True when an address or title names the role's own subject. Roles without a known subject fit every page."""
    for pattern, subject in _SUBJECT:
        if role and re.search(pattern, role, re.I):
            return bool(re.search(subject, text, re.I))
    return True


def query_for(query, role):
    """'launch review' is a meeting, not a request for customer reviews."""
    terms = focus(role)
    return f"{_MEETING.sub(r'', query).strip()} {terms}".replace("  ", " ") if terms else query


def first_party(host, query):
    """True when a part of the host name is a name used in the query."""
    names = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", query)}
    return bool(names & set(host.lower().split(".")[:-1]))


def own_words(words):
    """The words of a role that name its field, with close alternatives."""
    kept = [w for w in dict.fromkeys(words) if w not in _POST]
    for group, also in _ALSO:
        if group & set(kept):
            kept += [w for w in also if w not in kept]
    return kept
