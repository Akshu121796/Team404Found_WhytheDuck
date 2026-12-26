"""Login, site search, spam and role tests against an invented local site."""
import json
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest import mock
from urllib.parse import parse_qs, urlparse

import login
import server

LIST = "<p>Looking for the best barley mill for your farm? Our list has a mill for you. 1. Quern 2. Stamp 3. Rotor. All great.</p>"
PAGES = {
    "/a": "<title>Top 10 barley mills for 2031</title>" + LIST,
    "/b": "<title>The 10 best barley mills, ranked</title>" + LIST,
    "/c": "<title>Barley mill notes</title><p>I ran five barley mill designs for a month. I counted 300 jobs, 4 hours, 12 %, 9 days, 20 kg, 31 ms on one farm.</p><a href='/raw.csv'>Raw results (CSV)</a>",
    "/stage": "<title>Tents</title><p>A barley mill at a festival needs a permit and a queue plan.</p>",
    "/school": "<title>Class</title><p>A barley mill for a cooking class needs small tools.</p>",
}


class Site(BaseHTTPRequestHandler):
    posts = []

    def log_message(self, *a):
        pass

    def reply(self, body, status=200, **headers):
        self.send_response(status)
        self.send_header("Content-Type", "text/html")
        for k, v in headers.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(body.encode())

    def do_GET(self):
        u = urlparse(self.path)
        if u.path == "/login":
            return self.reply('<form method="post" action="/login"><input type="hidden" name="next" value="/"><input name="user">'
                              '<input name="pw" type="password"></form>')
        if u.path == "/search":
            time.sleep(0.05)
            q = parse_qs(u.query)["q"][0]
            hits = ["/a", "/b", "/c"] + (["/stage"] if "festival" in q else []) + (["/school"] if "cooking" in q else [])
            return self.reply('<a href="/login">Sign in</a>' + "".join(f'<a href="{h}">x</a>' for h in hits))
        if u.path == "/thread":
            if "sid=ok" in (self.headers.get("Cookie") or ""):
                return self.reply('<p>Signed in as mo</p><h1>Mill stops</h1><p>Reply 9: cleaning the filter fixed it.</p><a href="/thread?page=2">Next</a>')
            return self.reply("<h1>Mill stops</h1><p>Sign in to continue.</p><p>0 replies shown.</p>" + "<p>Forum rules apply to all.</p>" * 20)
        time.sleep(0.3)
        self.reply(PAGES.get(u.path, "none"))

    def do_POST(self):
        form = parse_qs(self.rfile.read(int(self.headers["Content-Length"])).decode())
        Site.posts.append(form)
        ok = form.get("user") == ["mo"] and form.get("pw") == ["s3cret"] and form.get("next") == ["/"]
        self.reply("", 303, Location="/thread", **({"Set_Cookie": "sid=ok; Path=/"} if ok else {}))


class Local(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.site = ThreadingHTTPServer(("127.0.0.1", 0), Site)
        threading.Thread(target=cls.site.serve_forever, daemon=True).start()
        cls.base = f"http://127.0.0.1:{cls.site.server_port}"
        cls.account = {"username": "mo", "password": "s3cret", "login_url": cls.base + "/login"}

    @classmethod
    def tearDownClass(cls):
        cls.site.shutdown()
        cls.site.server_close()

    def setUp(self):
        server.PAGE_CACHE.clear()
        login._SESSIONS.clear()
        patch = mock.patch.object(server, "you_contents", side_effect=AssertionError("must not ask You.com"))
        patch.start()
        self.addCleanup(patch.stop)

    def codes(self, r):
        return [w["code"] for w in r["warnings"]]

    def test_wall_is_reported_and_login_opens_it(self):
        url = self.base + "/thread"
        locked = server.inspect({"url": url, "query": "fix"})
        self.assertIn("login_required", self.codes(locked))
        wall = " ".join(server.open_slice({"url": url, "slice_id": x["slice_id"]})["content"] for x in locked["outline"])
        self.assertNotIn("0 replies", wall)
        o = server.inspect({"url": url, "query": "fix", "account": self.account})
        s = server.open_slice({"url": url, "slice_id": o["outline"][0]["slice_id"], "account": self.account})
        self.assertIn("cleaning the filter fixed it", s["content"])
        self.assertNotIn("login_required", self.codes(o))
        self.assertIn("partial", self.codes(o))
        self.assertNotIn("s3cret", json.dumps([o, s]))
        self.assertNotIn("Signed in as", s["content"])
        # The signed-in copy must not leak to a caller without the account.
        self.assertIn("login_required", self.codes(server.inspect({"url": url, "query": "fix"})))

    def test_account_is_not_sent_to_another_site(self):
        n = len(Site.posts)
        other = dict(self.account, login_url="https://elsewhere.test/login")
        self.assertFalse(login.applies(other, self.base + "/thread"))
        self.assertIn("login_required", self.codes(server.inspect({"url": self.base + "/thread", "query": "x", "account": other})))
        self.assertFalse(login.applies(dict(self.account, login_url="http://plain.test/login"), "http://plain.test/x"))
        self.assertEqual(len(Site.posts), n)

    def test_measured_page_beats_copied_lists_quickly(self):
        start = time.time()
        r = server.find({"query": "which barley mill for one farm", "source": {"search_url": self.base + "/search"}})["results"]
        self.assertLess(time.time() - start, 1.2)
        self.assertTrue(r[0]["url"].endswith("/raw.csv"))  # the measurements themselves
        self.assertTrue(r[1]["url"].endswith("/c"))
        self.assertGreater(r[0]["trust"], r[2]["trust"])
        self.assertTrue(all(set(x) == {"url", "title", "date", "trust", "why"} for x in r))

    def test_roles_get_different_first_results(self):
        def top(role):
            return server.find({"query": "what is a barley mill", "role": role,
                                "source": {"search_url": self.base + "/search"}})["results"][0]["url"].rsplit("/", 1)[1]
        self.assertEqual((top("planner of a festival"), top("cooking course teacher")), ("stage", "school"))


if __name__ == "__main__":
    unittest.main()
