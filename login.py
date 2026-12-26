"""Opens a page with the account supplied in the request, on that account's own site only."""
import hashlib
import threading
from collections import OrderedDict
from html.parser import HTMLParser
from http.cookiejar import CookieJar
from urllib.error import HTTPError
from urllib.parse import urlencode, urljoin, urlparse
from urllib.request import HTTPCookieProcessor, HTTPRedirectHandler, Request, build_opener

TIMEOUT = 6
_SESSIONS, _LOCK = OrderedDict(), threading.Lock()


def _site(url):
    p = urlparse(url)
    return p.scheme, (p.hostname or "").lower(), p.port


def _safe(url):
    p = urlparse(url)
    return p.scheme == "https" or (p.scheme == "http" and p.hostname in ("127.0.0.1", "localhost"))


def applies(account, url):
    """The account may be used only for the site it was supplied for."""
    if not isinstance(account, dict) or not _safe(url):
        return False
    if account.get("login_url"):
        return _site(account["login_url"]) == _site(url)
    return bool(account.get("cookie"))


def key(account, url):
    """Keeps one account's pages apart from another's without storing the secret."""
    if not applies(account, url):
        return ""
    return hashlib.sha256(repr(sorted((k, str(v)) for k, v in account.items())).encode()).hexdigest()[:16]


class _SameSite(HTTPRedirectHandler):
    def __init__(self, site):
        self.site = site

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        if _site(newurl) != self.site:
            raise HTTPError(newurl, code, "Redirect to another site refused while signed in", headers, fp)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


class _Form(HTMLParser):
    """The first form that has a password field."""

    def __init__(self):
        super().__init__()
        self.current, self.found = None, None

    def handle_starttag(self, tag, attrs):
        a = {k: v or "" for k, v in attrs}
        if tag == "form":
            self.current = {"action": a.get("action", ""), "fields": {}, "user": None, "password": None}
        elif tag == "input" and self.current is not None and a.get("name"):
            kind = a.get("type", "text").lower()
            if kind == "password":
                self.current["password"] = a["name"]
                self.found = self.found or self.current
            elif kind in ("text", "email", "tel") and not self.current["user"]:
                self.current["user"] = a["name"]
            elif kind == "hidden":
                self.current["fields"][a["name"]] = a.get("value", "")

    def handle_endtag(self, tag):
        if tag == "form":
            self.current = None


def session(account, url, agent):
    """An opener holding this account's cookies, signed in when a login page is given."""
    k = key(account, url)
    with _LOCK:
        if k in _SESSIONS:
            return _SESSIONS[k]
    opener = build_opener(HTTPCookieProcessor(CookieJar()), _SameSite(_site(url)))
    opener.addheaders = [("User-Agent", agent)]
    if account.get("cookie"):
        opener.addheaders.append(("Cookie", str(account["cookie"]).replace("\r", "").replace("\n", "")))
    elif account.get("username") and account.get("password"):
        with opener.open(account["login_url"], timeout=TIMEOUT) as r:
            page_url, form = r.geturl(), _Form()
            form.feed(r.read(500_000).decode("utf-8", "replace"))
        f = form.found
        if not f or not f["user"]:
            raise ValueError("No sign-in form found on the login page.")
        action = urljoin(page_url, f["action"] or page_url)
        if _site(action) != _site(url):
            raise ValueError("The sign-in form posts to another site.")
        data = dict(f["fields"], **{f["user"]: account["username"], f["password"]: account["password"]})
        opener.open(Request(action, data=urlencode(data).encode(), method="POST"), timeout=TIMEOUT).close()
    with _LOCK:
        _SESSIONS[k] = opener
        while len(_SESSIONS) > 20:
            _SESSIONS.popitem(last=False)
    return opener
