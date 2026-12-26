"""Release, table-row and key-sentence tests with invented pages."""
import unittest
from unittest import mock

import answer
import releases
import server

LIST = ("<title>Quillo releases</title><h1>Releases</h1><table><tr><th>Version</th><th>Date</th></tr>"
        "<tr><td>4.3.0-preview1</td><td>2031-04-02</td></tr><tr><td>4.2.1</td><td>2031-03-01</td></tr>"
        "<tr><td>4.2.0</td><td>2031-01-09</td></tr><tr><td>4.1.0</td><td>2030-06-05</td></tr></table>"
        '<a href="/news/quillo-4-2-0-released/">a</a><a href="/news/quillo-4-2-1-released/">b</a>'
        '<a href="/news/quillo-4-1-0-released/">c</a>')


class Releases(unittest.TestCase):
    def top(self, query):
        def hits(q, max_age=None):
            return [{"url": u, "title": u, "date": None, "trust": 0.5, "why": "x"}
                    for u in ("https://someblog.test/which-quillo/", "https://www.quillo-lang.test/releases/")]
        server.PAGE_CACHE.clear()
        with mock.patch.object(server, "you_search", hits), mock.patch.object(server, "fetch", return_value=LIST), \
                mock.patch.object(server, "you_contents", return_value=None):
            return [r["url"] for r in server.find({"query": query})["results"]]

    def test_announcement_then_own_site_then_blogs(self):
        for query, page in (("newest Quillo 4.x series release as of May 1 2031", "4-2-0"),
                            ("previous to newest Quillo 4.x series release as of May 1 2031", "4-1-0"),
                            ("newest Quillo 4.x series release as of December 1 2030", "4-1-0")):
            with self.subTest(query):
                urls = self.top(query)
                self.assertTrue(urls[0].endswith(f"quillo-{page}-released/"), urls)
                self.assertIn("someblog", urls[-1])

    def test_version_named_after_another_date_is_not_out_yet(self):
        text = "Birthday release on 2031-01-09. Version 4.3.0 is planned.\n2031-01-09 | 4.2.0\n2031-08-01 | 4.3.0"
        self.assertEqual(releases.series([text], "newest Quillo release as of May 1 2031")[0], (4, 2))
        self.assertFalse(releases.announces("https://q.test/pub/quillo-4.2.0.tar.gz", (4, 2)))

    def test_short_names_need_an_exact_site(self):
        self.assertTrue(releases.official("https://zo.test/doc", "newest Zo release"))
        self.assertFalse(releases.official("https://zoology.test/doc", "newest Zo release"))


class SmallAnswers(unittest.TestCase):
    def first(self, html, query):
        server.PAGE_CACHE.clear()
        with mock.patch.object(server, "fetch", return_value=html), mock.patch.object(server, "you_contents", return_value=None):
            o = server.inspect({"url": "http://t.test/p", "query": query})["outline"][0]
            return server.open_slice({"url": "http://t.test/p", "slice_id": o["slice_id"]})["content"]

    def test_only_the_asked_rows_come_back(self):
        rows = "".join(f"<tr><td>Land{chr(97 + i)}</td><td>{i}</td><td>{i + 3}</td></tr>" for i in range(20))
        got = self.first("<h1>Medals</h1><table><tr><th>Country</th><th>Gold</th><th>Total</th></tr>" + rows + "</table>",
                         "medal table Landf total medals")
        self.assertEqual(got.splitlines()[-1], "Landf | 5 | 8")
        self.assertIn("Country | Gold | Total", got)
        self.assertNotIn("Landg", got)

    def test_one_cell_per_line_list(self):
        cells = "".join(f"<div>Land{chr(97 + i)}</div><div>{i}</div><div>-</div><div>{i + 3}</div>" for i in range(20))
        got = self.first("<h1>Medals</h1><div>Team</div><div>Gold</div><div>Silver</div><div>Total</div>" + cells,
                         "medal list Landf total medals")
        self.assertIn("Landf\n5\n-\n8", got)
        self.assertIn("Gold", got)
        self.assertNotIn("Landg", got)

    def test_deciding_sentence_beats_scattered_words(self):
        noise = "".join(f"<p>The keeper spoke of a harbour lamp. Duty was noted {i}. A ship was seen. Night fell on the keeper and lamp.</p>" * 5
                        for i in range(12))
        key = "A keeper owes every ship at night the duty of a lit lamp, whatever the harbour pays."
        got = self.first(f"<h1>Ruling</h1>{noise}<p>{key}</p>{noise}", "keeper owes ship at night duty of lit lamp harbour pays")
        self.assertIn(key, got)


if __name__ == "__main__":
    unittest.main()
