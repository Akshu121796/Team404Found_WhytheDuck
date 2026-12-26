"""What a role needs from a search. General families of work, not particular tasks."""
import re

FAMILIES = (
    (r"financ|account|budget|procure|purchas|cfo|buyer", "pricing cost free tier per month"),
    (r"secur|complian|privacy|risk|ciso|audit", "security isolation encryption patching"),
    (r"engineer|develop|architect|devops|sre|program|technical", "limits memory CPU quotas documentation"),
    (r"legal|lawyer|counsel|attorney", "terms law regulation"),
    (r"sales|market", "customers comparison use cases"),
)
_MEETING = re.compile(r"\b(launch|production|readiness|design|architecture)[- ]review\b", re.I)


def focus(role):
    for pattern, terms in FAMILIES:
        if role and re.search(pattern, role, re.I):
            return terms
    return ""


def query_for(query, role):
    """'launch review' is a meeting, not a request for customer reviews."""
    terms = focus(role)
    return f"{_MEETING.sub(r'', query).strip()} {terms}".replace("  ", " ") if terms else query


def first_party(host, query):
    """True when a part of the host name is a name used in the query."""
    names = {w.lower() for w in re.findall(r"[A-Za-z]{3,}", query)}
    return bool(names & set(host.lower().split(".")[:-1]))
