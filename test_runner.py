"""Exercise the worker and HTTP handler offline, with a fresh workspace per test."""

import csv
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, call

from app import Handler
from penpals import Collector, Search


FIRST = """
<span class=footnote>3 PenpalsNow ads match your requirements. Displaying ads 1 - 2</span>
<td>
    <span class=ppadkey>Gender:</span><span class=ppadvaluebold>female</span>
    <span class=ppadkey>Age Group:</span><span class=ppadvaluebold>31-40</span>
    <span class=ppadkey>City &amp; Country:</span><span class=ppadvalue>United States</span>
    <span class=ppadvaluemsg>Hi, there!<br>Hello</span>
</td>
<td><span class=ppadvaluemsg></span></td>
<form method=post action="/do/search.html">
    <input name=numb value="2"><input name=transfer value="cursor">
    <input name=search value="Next 5 pen pal ads">
</form>
"""
LAST = """
<span class=footnote>3 PenpalsNow ads match your requirements. Displaying ads 3 - 3</span>
<td><span class=ppadvaluemsg>Olá!</span></td>
"""
NEXT_FORM = {"numb": "2", "transfer": "cursor", "search": "Next 5 pen pal ads"}


def csv_rows(raw):
    return list(csv.reader(io.StringIO(raw.decode("utf-8-sig"), newline="")))


class RunnerTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.fetch = Mock(side_effect=[FIRST, LAST])
        self.collector = Collector(self.root, fetch=self.fetch, delay=0)
        self.addCleanup(lambda: self.collector.close())

    def finish(self, expected="complete"):
        self.collector.wait(5)
        view = self.collector.view()
        self.assertEqual(view["run"]["state"], expected, view["run"])
        self.assertNotIn("form", view["run"])
        return view

    def test_full_search_saves_blank_listings_and_exports_both_formats(self):
        search = Search("US", "31-40", "female")
        self.collector.start(search)
        run = self.finish()["run"]
        self.assertEqual(self.fetch.call_args_list, [call(search.first_form()), call(NEXT_FORM)])
        self.assertEqual((run["scanned"], run["total"], run["pages"]), (3, 3, 2))
        archive = self.root / "exports" / (run["name"] + ".csv")
        self.assertEqual(csv_rows(archive.read_bytes()), [
            ["Email address", "Name", "Country", "Age", "Gender", "Message"],
            ["", "", "United States", "31-40", "female", "Hi, there!\nHello"],
            ["", "", "", "", "", ""],
            ["", "", "", "", "", "Olá!"],
        ])
        self.assertEqual(csv_rows(self.collector.export(message_only=True)[1]),
                         [["Message"], ["Hi, there!\nHello"], ["Olá!"]])

    def test_pause_mid_request_then_resume_after_reopening(self):
        def pause_during_fetch(form):
            self.collector.stop()
            return FIRST

        self.fetch.side_effect = pause_during_fetch
        self.collector.start(Search())
        view = self.finish("paused")
        self.assertEqual(view["count"], 2)
        self.collector.close()
        self.fetch = Mock(return_value=LAST)
        self.collector = Collector(self.root, fetch=self.fetch, delay=0)
        self.assertEqual(self.collector.view(), view)
        self.collector.start()
        resumed = self.finish()
        self.fetch.assert_called_once_with(NEXT_FORM)
        self.assertEqual(resumed["run"]["name"], view["run"]["name"])
        self.assertEqual([row["content"] for row in resumed["rows"]], ["Hi, there!\nHello", "", "Olá!"])

    def test_public_name_visible_without_import_and_preserved_after_clear(self):
        self.fetch.side_effect = [FIRST.replace("<td>", "<td><span class=ppadkey>Name:</span>"
                                                 "<span class=ppadvaluebold>Casey B.</span>", 1)]
        self.collector.start(Search(pages=1))
        view = self.finish()
        self.assertEqual(view["rows"][0]["name"], "Casey B.")
        self.assertEqual(view["rows"][0]["email"], "")
        self.assertEqual(self.collector.view(query="casey")["found"], 1)
        self.assertEqual(csv_rows(self.collector.export()[1])[1][:2], ["", "Casey B."])
        self.collector.contacts_from(b'Email,Name,Message\nqa@sampleletters.co,Other,"Hi, there! Hello"')
        self.assertEqual(csv_rows(self.collector.export()[1])[1][:2], ["qa@sampleletters.co", "Casey B."])
        self.collector.contacts_from(None)
        self.assertEqual(self.collector.view()["rows"][0], view["rows"][0])
        self.collector.close()
        self.collector = Collector(self.root, fetch=self.fetch, delay=0)
        self.assertEqual(self.collector.view(), view)

    def test_resume_legacy_search_keeps_earlier_rows_and_fetches_only_next_page(self):
        def stop_after_first(form):
            self.collector.stop()
            return FIRST

        self.fetch.side_effect = stop_after_first
        self.collector.start(Search())
        self.finish("paused")
        with self.collector.db as db:
            db.execute("UPDATE listings SET fields=json_remove(fields, '$.name')")
        self.collector.close()
        self.fetch.reset_mock()
        self.fetch.side_effect = [LAST.replace("<td>", "<td><span class=ppadkey>Name:</span>"
                                               "<span class=ppadvalue>River</span>"
                                               "<span class=ppadkey>Age Group:</span>"
                                               "<span class=ppadvalue>23-30</span>")]
        self.collector = Collector(self.root, fetch=self.fetch, delay=0)
        self.collector.start()
        view = self.finish()
        self.fetch.assert_called_once_with(NEXT_FORM)
        self.assertEqual([r["name"] for r in view["rows"]], ["", "", "River"])
        self.assertEqual([r["name_checked"] for r in view["rows"]], [False, False, True])
        self.assertEqual([r[1] for r in csv_rows(self.collector.export()[1])[1:]], ["", "", "River"])

    def test_repeated_page_does_not_advance_cursor_or_duplicate_rows(self):
        self.fetch.side_effect = [FIRST, FIRST, LAST]
        self.collector.start(Search())
        view = self.finish("error")
        self.assertTrue(view["run"]["error"])
        self.assertEqual((view["count"], view["run"]["scanned"]), (2, 2))
        self.collector.start()
        resumed = self.finish()
        self.assertEqual(resumed["count"], 3)
        self.assertEqual(resumed["run"]["error"], "")
        self.assertEqual(self.fetch.call_args_list[1:], [call(NEXT_FORM), call(NEXT_FORM)])

    def test_failed_final_archive_resumes_after_reopening_without_fetching(self):
        folder = self.root / "exports"
        folder.touch()  # Prevent creation of the export directory.
        self.collector.start(Search(pages=1))
        failed = self.finish("error")
        name, expected = self.collector.export()
        self.collector.close()
        folder.unlink()
        self.collector = Collector(self.root, fetch=self.fetch, delay=0)
        self.collector.start()
        recovered = self.finish()
        self.fetch.assert_called_once()
        self.assertEqual(recovered["rows"], failed["rows"])
        self.assertEqual(recovered["run"]["error"], "")
        self.assertEqual((folder / name).read_bytes(), expected)

    def test_failed_partial_archive_retry_keeps_the_search_paused(self):
        def pause_during_fetch(form):
            self.collector.stop()
            return FIRST

        folder = self.root / "exports"
        folder.touch()
        self.fetch.side_effect = pause_during_fetch
        self.collector.start(Search())
        failed = self.finish("error")
        folder.unlink()
        self.collector.start()
        self.finish("paused")
        self.fetch.assert_called_once()
        partial = folder / (failed["run"]["name"] + "-partial-2.csv")
        self.assertEqual(partial.read_bytes(), self.collector.export()[1])
        self.fetch.side_effect = [LAST]
        self.collector.start()
        self.assertEqual(self.finish()["count"], 3)
        self.fetch.assert_called_with(NEXT_FORM)

    def request(self, path, body=None, origin="http://127.0.0.1:8000", mime="application/json"):
        method = "GET" if body is None else "POST"
        body = body or b""
        request = (f"{method} {path} HTTP/1.1\r\nHost: 127.0.0.1:8000\r\nOrigin: {origin}\r\n"
                   f"Content-Type: {mime}\r\nContent-Length: {len(body)}\r\n\r\n")
        reply = io.BytesIO()
        connection = Mock()
        connection.makefile.return_value = io.BytesIO(request.encode() + body)
        connection.sendall = reply.write
        server = SimpleNamespace(server_port=8000, collector=self.collector)
        Handler(connection, ("127.0.0.1", 1234), server)
        headers, data = reply.getvalue().split(b"\r\n\r\n", 1)
        return headers.decode("ascii"), data

    def test_contact_import_download_clear_and_restart(self):
        self.collector.start(Search(pages=1))
        self.finish()
        address = "qa+pen@sampleletters.co"
        name = "River Finch"
        raw = f'Email address,Name,Message\r\n{address},{name},"Hi, there! Hello"\r\n'.encode()
        for mime, content, expected in [
            ("application/json", raw, "415"),
            ("text/csv", b"Email,Name\n", "400"),
            ("text/csv", raw, "200"),
        ]:
            headers, _ = self.request("/api/contacts", content, mime=mime)
            self.assertIn(expected, headers.splitlines()[0])

        for query in ("sampleletters", "finch"):
            view = json.loads(self.request("/api/records?q=" + query)[1])
            self.assertEqual((view["count"], view["found"], view["contacts"], view["matches"]), (2, 1, 1, 1))
            row = view["rows"][0]
            self.assertEqual((row["email"], row["name"]), (address, name))
        full = csv_rows(self.request("/download.csv")[1])
        self.assertEqual(full[1][:2], [address, name])
        self.assertEqual(full[2][:2], ["", ""])
        messages = self.request("/download.csv?format=messages")[1]
        database = self.collector.db_path.read_bytes()
        for value in (address, name):
            self.assertNotIn(value.encode(), messages)
            self.assertNotIn(value.encode(), database)
        self.assertEqual(self.fetch.call_count, 1)

        self.request("/api/clear-contacts", b"{}")
        cleared = self.collector.view()
        self.assertEqual(cleared["contacts"], 0)
        self.assertEqual((cleared["rows"][0]["email"], cleared["rows"][0]["name"]), ("", ""))
        self.assertEqual(csv_rows(self.request("/download.csv")[1])[1][:2], ["", ""])
        self.request("/api/contacts", raw, mime="text/csv")
        self.collector.close()
        self.collector = Collector(self.root, fetch=self.fetch, delay=0)
        self.assertEqual(self.collector.view(), cleared)

    def test_legacy_contact_file_fills_only_email_in_preview_and_archive(self):
        address = "qa+pen@sampleletters.co"
        raw = f'Email,Content\r\n{address},"Hi, there! Hello"\r\n'.encode()
        headers, _ = self.request("/api/contacts", raw, mime="text/csv")
        self.assertIn("200 OK", headers)
        self.collector.start(Search(pages=1))
        view = self.finish()
        row = view["rows"][0]
        self.assertEqual((row["email"], row["name"]), (address, ""))
        archive = self.root / "exports" / (view["run"]["name"] + ".csv")
        self.assertEqual(csv_rows(archive.read_bytes())[1][:2], [address, ""])

    def test_selected_ad_matches_the_same_listing_in_preview_and_export(self):
        headers, script = self.request("/selection.js")
        self.assertIn("200 OK", headers)
        self.assertIn(b"makePenPalBookmark", script)
        self.collector.start(Search(pages=1))
        self.finish()
        address = "qa+pen@sampleletters.co"
        for country, expected in (("Canada", ""), ("United States", address)):
            raw = ('\ufeff"Email address","Name","Country","Age","Gender","Message"\r\n'
                   f'"{address}","Test","{country}","31-40","female","Hi, there!\nHello"\r\n')
            headers, _ = self.request("/api/contacts", raw.encode(), mime="text/csv")
            self.assertIn("200 OK", headers)
            data = json.loads(self.request("/api/records")[1])
            self.assertEqual(data["matches"], int(bool(expected)))
            self.assertEqual(data["rows"][0]["email"], expected)
            self.assertEqual(csv_rows(self.request("/download.csv")[1])[1][0], expected)
        self.fetch.assert_called_once()

    def test_api_page_limit_and_download(self):
        headers, _ = self.request("/api/search", b'{"country":"US","pages":1}')
        self.assertIn("200 OK", headers)
        run = self.finish()["run"]
        self.fetch.assert_called_once()
        self.assertEqual((run["scanned"], run["total"]), (2, 3))
        with self.assertRaises(ValueError):
            self.collector.start()
        for suffix, messages in [("", False), ("?format=messages", True)]:
            headers, body = self.request("/download.csv" + suffix)
            name, expected = self.collector.export(message_only=messages)
            self.assertIn("200 OK", headers)
            self.assertIn("Content-Type: text/csv; charset=utf-8", headers)
            self.assertIn(f'Content-Disposition: attachment; filename="{name}"', headers)
            self.assertIn(f"Content-Length: {len(expected)}", headers)
            self.assertEqual(body, expected)

    def test_api_rejects_cross_origin_requests_and_invalid_limits(self):
        for path, body in [("/download.csv", None), ("/api/search", b"{}")]:
            headers, _ = self.request(path, body, origin="https://example.org")
            self.assertIn("403 Forbidden", headers)
        for body in (b'{"pages":-1}', b'{"pages":true}', b'{"pages":1.5}'):
            headers, _ = self.request("/api/search", body)
            self.assertIn("400 Bad Request", headers)
        self.fetch.assert_not_called()


if __name__ == "__main__":
    unittest.main()
