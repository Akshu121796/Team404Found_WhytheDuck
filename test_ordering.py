"""Result order, outline size and co-recipient tests with invented pages."""
import json
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest import mock

import ordering
import releases
import server


def hit(url, title="t"):
    return {"url": url, "title": title, "date": None, "trust": 0.5, "why": "x"}


def find(query, urls, pages):
    server.PAGE_CACHE.clear()
    with mock.patch.object(server, "you_search", side_effect=lambda q, m=None: [hit(u, u) for u in urls]), \
            mock.patch.object(server, "fetch", side_effect=lambda u: pages[u]), \
            mock.patch.object(server, "you_contents", return_value=None):
        return [r["url"] for r in server.find({"query": query})["results"]]


class Order(unittest.TestCase):
    def test_the_opinion_itself_comes_first(self):
        q = "Orrin v. Velmora, 415 F.3d 1303 (Fed. Cir. 2005) reading of a claim"
        urls = ["https://notes.test/orrin", "https://law.test/cases/415-f3d-1303.html", "https://files.ca9.uscourts.gov/opinions/1.pdf"]
        self.assertEqual(set(find(q, urls, {})[:2]), set(urls[1:]))
        for path in ("/us/372/335/", "/usrep372/usrep372335.pdf"):
            self.assertTrue(ordering.is_ruling("https://law.test" + path, "A v. B 372 U.S. 335 (1963)"))
        self.assertFalse(ordering.is_ruling("https://law.test/us/372/3351/", "A v. B 372 U.S. 335 (1963)"))

    def test_birth_question_prefers_a_page_that_states_one(self):
        a, b = "http://f.test/River", "http://f.test/Tamsin_Quill"
        pages = {a: "<title>River</title><p>The river is long.</p>" * 20,
                 b: "<title>Tamsin Quill</title><p>Tamsin Quill, born 4 May 1776, was an explorer.</p>" + "<p>She sailed.</p>" * 60}
        self.assertEqual(find("explorer who gave her name to the river birth date", [a, b], pages)[0], b)

    def test_each_relative_is_shown_before_repeats(self):
        urls = ["http://a.test/Wren-Quill", "http://b.test/Ada_Quill", "http://a.test/Ada-Quill", "http://a.test/Tam-Quill"]
        self.assertEqual([r["url"] for r in ordering.one_per_relative([hit(u) for u in urls])][:3], [urls[0], urls[1], urls[3]])

    def test_co_recipient_page_is_offered(self):
        here, other = "http://p.test/prizes/1935/ada/facts/", "http://p.test/prizes/1935/bo/facts/"
        page = f'<title>Ada</title><p>Ada Quill, born 4 May 1897.</p><a href="{other}">Bo</a>' + "<p>Prize.</p>" * 90
        self.assertIn(other, find("chemistry prize co-laureate birth", [here, "http://x.test/1", "http://x.test/2"], {here: page})[:3])

    def test_the_partner_asked_for_leads(self):
        here, other = "http://p.test/prizes/1935/ada/facts/", "http://p.test/prizes/1935/bo/facts/"
        page = (f'<title>Ada</title><p>Ada Quill, born 4 May 1897. She shared her prize.</p><a href="{other}">Bo</a>' + "<p>Prize.</p>" * 90)
        self.assertEqual(find("chemistry prize male co-laureate birth", [here, "http://x.test/1"], {here: page})[0], other)

    def test_a_table_with_other_figures_is_left_out(self):
        row = "<table><tr><th>Team</th><th>GF</th><th>GA</th></tr><tr><td>Velmora</td><td>{}</td><td>4</td></tr></table>" + "<p>Notes.</p>" * 200
        a, b = "http://f.test/velmora-qualifying", "http://f.test/final-standings"
        self.assertEqual(find("2031 cup final standings Velmora GF", [a, b], {a: row.format(15), b: row.format(14)}), [b])

    def test_own_site_by_joined_name_and_initials(self):
        for url, q in (("https://www.velmoragate.test/x", "Velmora Gate Bridge year"), ("https://www.nqs.test/x", "National Quill Service history"),
                       ("https://news.velmora.test/x", "Velmora launch year")):
            self.assertTrue(releases.official(url, q), url)
        self.assertFalse(releases.official("https://velmoraguidedtours.test/x", "Velmora Tower history"))
        self.assertFalse(releases.official("https://physicsdaily.test/x", "Velmora physics prize"))

    def test_same_document_is_listed_once(self):
        got = ordering.unique([hit("https://www.a.test/d/?amp=", "D"), hit("https://a.test/d/", "D"), hit("https://a.test/e/", "D")])
        self.assertEqual(len(got), 2)
        got = ordering.unique([hit("https://a.test/codes/codes.xml", "D"), hit("https://a.test/codes", "D")])
        self.assertEqual([r["url"] for r in got], ["https://a.test/codes"])


class Size(unittest.TestCase):
    def test_same_page_is_read_once_for_callers_at_the_same_time(self):
        calls = []

        def slow(u):
            calls.append(u)
            time.sleep(0.2)
            return "<p>The lamp burns oil at night.</p>" * 60
        server.PAGE_CACHE.clear()
        with mock.patch.object(server, "fetch", side_effect=slow), ThreadPoolExecutor(4) as pool:
            list(pool.map(lambda _: server.load("http://t.test/once", True), range(4)))
        self.assertEqual((len(calls), server.LOADING), (1, {}))

    def test_outline_is_cheaper_than_the_evidence(self):
        html = "".join(f"<h2>Lamp part {i}</h2><p>The lamp has a wick number {i} and it burns oil at night. {'It glows. ' * 30}</p>" for i in range(60))
        server.PAGE_CACHE.clear()
        with mock.patch.object(server, "fetch", return_value=html), mock.patch.object(server, "you_contents", return_value=None):
            r = server.inspect({"url": "http://t.test/lamp", "query": "lamp wick oil"})
        self.assertLessEqual(len(r["outline"]), 7)
        self.assertLess(len(json.dumps(r)), 2500)

    def test_page_copy_from_search_provider_opens(self):
        page = server._markdown_to_page("http://t.test/md", "# Lamp\n" + "The lamp burns oil at night.\n\n" * 60)
        server.PAGE_CACHE.clear()
        with mock.patch.object(server, "fetch", side_effect=OSError("refused")), mock.patch.object(server, "you_contents", return_value=page):
            self.assertTrue(server.inspect({"url": "http://t.test/md", "query": "lamp oil"})["outline"])

    def test_footnote_marks_leave_the_value(self):
        html = ("<table><tr><th>Team</th><th>Gold</th></tr><tr><td>Velmora<span style='display:none'>x</span><sup style='visibility:hidden'>"
                "\u2021</sup></td><td>4</td></tr><tr><td>Orrin\u2021</td><td>5</td></tr></table>" + "<p>Notes.</p>" * 200)
        server.PAGE_CACHE.clear()
        with mock.patch.object(server, "fetch", return_value=html), mock.patch.object(server, "you_contents", return_value=None):
            text = "\n".join(s["content"] for s in server.load("http://t.test/teams", True)[1])
        self.assertIn("Orrin | 5", text)
        self.assertNotRegex(text, r"Velmora\d|\u2021")

    def test_unread_pages_survive_a_registry_question(self):
        a, b = "http://f.test/other", "http://f.test/codes"
        row = "<table><tr><th>Name</th><th>Id</th></tr><tr><td>VX-8</td><td>41</td></tr></table>" + "<p>Notes.</p>" * 200
        self.assertEqual(set(find("code registry VX-8 id", [a, b], {a: row})), {a, b})


    def test_page_serves_the_role_that_ranked_it_highest(self):
        """Agents run every role's search first and open the pages afterwards."""
        server.ROLE_FOCUS.clear()
        price, wall = hit("https://a.test/pricing", "P"), hit("https://a.test/security", "S")
        server.remember_role([price], "finance")
        server.remember_role([wall, price], "security")
        self.assertIn("pricing", server.role_focus(price["url"]))
        self.assertIn("isolation", server.role_focus(wall["url"]))
        server.ROLE_FOCUS.clear()

    def test_price_list_comes_before_worked_examples(self):
        shown = ("<h1>Lamp pricing</h1><h2>Example</h2><p>Suppose you light 9 lamps: 9 x $0.20 = $1.80 in total.</p>"
                 "<h2>Rates</h2><p>Each lamp-hour costs $0.0042, first 700 hours free per month.</p>"
                 + "<h2>Care</h2>" + "<p>Wipe every lamp with a dry cloth before you light it again.</p>" * 60)
        server.PAGE_CACHE.clear()
        server.remember_role([hit("http://l.test/pricing", "P")], "finance")
        with mock.patch.object(server, "fetch", return_value=shown), mock.patch.object(server, "you_contents", return_value=None):
            _, slices = server.load("http://l.test/pricing", True)
            ranked = server.rank_slices(slices, "Velmora lamps " + server.role_focus("http://l.test/pricing"))
        place = {k: next(i for i, s in enumerate(ranked) if k in s["content"]) for k in ("$0.0042", "$1.80")}
        self.assertLess(place["$0.0042"], place["$1.80"])
        server.ROLE_FOCUS.clear()

    def test_contents_page_is_no_evidence(self):
        s = lambda i, text: {"slice_id": f"s{i}", "kind": "section", "title": "Page", "content": text}
        toc = s(0, "Isolation and namespaces ........ 12\nSandbox and seccomp ........ 14")
        body = s(1, "Each tenant runs in a sandbox; seccomp and namespaces keep tenants apart.")
        self.assertEqual(server.role_facts([toc, body], "wall"), [1])

    def test_every_page_of_a_long_pdf_is_read(self):
        import io
        import pdftext
        from pypdf import PdfWriter
        w = PdfWriter()
        for _ in range(60):
            w.add_blank_page(200, 200)
        data = io.BytesIO()
        w.write(data)
        self.assertEqual([n for n, _ in pdftext.page_texts(data.getvalue(), 300)], list(range(1, 61)))
        self.assertEqual(len(pdftext.page_texts(data.getvalue(), 20)), 20)

    def test_ruling_that_names_the_parties(self):
        q = "Ada v. Quill Corp., 415 F.3d 1303 (Fed. Cir. 2031) claim"
        self.assertTrue(ordering.names_parties("https://c.test/opinion/77/ada-v-quill-corporation/", q))
        self.assertFalse(ordering.names_parties("https://c.test/opndir/071317P.pdf", q))
        self.assertTrue(ordering.is_ruling("https://j.test/415/f3d/1303/ada-v-quill", q))

    def test_original_designer_is_the_eldest(self):
        son, wife, father = (hit(f"https://a.test/w/{n}_Quill", n) for n in ("Bo", "Cy", "Ada"))
        text = {son["url"]: "Bo Quill, born 4 May 1837.", wife["url"]: "Cy Quill, born 2 May 1843.", father["url"]: "Ada Quill, born 1 June 1806."}
        got = ordering.eldest_first([son, wife, father], text, "birth year of the original bridge designer")
        self.assertEqual(got[0]["url"], father["url"])
        self.assertEqual(ordering.eldest_first([son, wife, father], text, "birth year of the engineer")[0]["url"], son["url"])

    def test_subject_and_its_own_page(self):
        self.assertEqual(ordering.subject("Harrow Gate Bridge opening year"), "Harrow Gate Bridge")
        self.assertEqual(ordering.subject("2031 Velmoran census people by place"), "2031 Velmoran census")
        self.assertEqual(ordering.subject("longest river in Velmora"), "")
        self.assertTrue(ordering.article_on("https://a.test/w/Harrow_Gate_Bridge", "Harrow Gate Bridge"))
        self.assertFalse(ordering.article_on("https://a.test/w/Harrow_Gate_Bridge_toll", "Harrow Gate Bridge"))

    def test_slow_file_is_replaced_by_the_search_copy(self):
        import time
        copy = server._markdown_to_page("http://s.test/big.pdf", "# Report\n" + "Accepted papers: 41.\n\n" * 40)
        server.PAGE_CACHE.clear()
        def slow(url, account=None):
            time.sleep(5)
            raise OSError("late")
        start = time.time()
        with mock.patch.object(server, "fetch", side_effect=slow), mock.patch.object(server, "you_contents", return_value=copy):
            self.assertTrue(server.load("http://s.test/big.pdf", True)[1])
        self.assertLess(time.time() - start, 4)


if __name__ == "__main__":
    unittest.main()
