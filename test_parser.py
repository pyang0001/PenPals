"""Offline tests for the public results parser."""

import unittest

from penpals_parser import Listing, Page, ParseError, parse_page


_QUICK = """
<form method="post" action="/do/search.html">
    <input type="hidden" name="numb" value="0">
    <input type="submit" name="search" value="Find penpals!">
</form>
"""
_NEXT = """
<form action="/do/search.html" METHOD=POST>
    <input type="submit" name="back" value="Previous 5 pen pal ads">
    <input type="hidden" name="numb" value="10">
    <input type="hidden" name="transfer" value="||X||||X||US||X||">
    <input type="submit" name="search" value="Next 5 pen pal ads">
</form>
"""


def _ad(message):
    return f"""
    <table><tr><td>
        <span class=ppadkey>Name:</span><span class=ppadvaluebold>River K.</span>
        <span class=ppadkey>Gender:</span><span class=ppadvaluebold>female</span>
        <span class=ppadkey>Age Group:</span><span class=ppadvaluebold>31-40</span>
        <span class=ppadkey>E-Mail Address:</span>
        <a class="showemail ppadvaluebold" href="#">Hidden</a><br>
        <span class=ppadkey>City &amp; Country:</span>
        <address><span class=ppadvalue>Town<br>United States<br></span></address>
        <span class=ppadkey>Hobbies:</span><span class=ppadvalue>Ignored</span>
        <span class=ppadkey>Penpal message / wishes:</span><br>
        <span class=ppadvaluemsg>{message}</span>
        <span class=ppaddatekey>Last modified:</span><span class=ppaddatevalue>20250122</span>
    </td></tr></table>"""


def _html(*messages, start=6, total=11, form=_NEXT):
    end = start + len(messages) - 1
    heading = f"""<span class=footnote><span class=titlesubsection>{total:,}</span>
        PenpalsNow ads match your requirements. Displaying ads
        <span class=titlesubsection>{start} - {end}</span></span>"""
    return _QUICK + heading + "".join(_ad(msg) for msg in messages) + form


class ParserTests(unittest.TestCase):
    def test_fields_and_next_form(self):
        page = parse_page(_html("First", "Second", "", "First", "Fifth", total=17413), 5)
        self.assertEqual((page.total, page.end), (17413, 10))
        self.assertEqual(page.listings[0], Listing("United States", "31-40", "female", "2025-01-22", "First", "River K."))
        self.assertEqual([ad.content for ad in page.listings], ["First", "Second", "", "First", "Fifth"])
        self.assertEqual(page.next_form, {
            "numb": "10", "transfer": "||X||||X||US||X||", "search": "Next 5 pen pal ads",
        })

    def test_last_page_missing_optional_values_and_distinct_ads(self):
        html = _html("A", "B", start=11, total=12, form="")
        html = html.replace('<span class=ppadvaluebold>31-40</span>', "", 1)
        html = html.replace("Town<br>United States<br>", "Côte d’Ivoire", 1)
        page = parse_page(html, 10)
        self.assertIsNone(page.next_form)
        self.assertEqual([ad.country for ad in page.listings], ["Côte d’Ivoire", "United States"])
        self.assertEqual([ad.age_group for ad in page.listings], ["", "31-40"])
        self.assertEqual([ad.name for ad in page.listings], ["", "River K."])

    def test_names_stay_with_their_own_ad(self):
        html = _html("A", "B", "C", start=1, total=3, form="")
        html = html.replace("River K.", "<b>Léa</b> &amp; Co", 1)
        html = html.replace("<span class=ppadvaluebold>River K.</span>", "", 1)
        self.assertEqual([a.name for a in parse_page(html, 0).listings], ["Léa & Co", "", "River K."])

    def test_names_exclude_hidden_values_contact_details_and_mixed_ages(self):
        html = _html("A", start=1, total=1, form="")
        for bad in ("<span hidden>Not displayed</span>", "@handle", "a&#64;site.org", "a (at) site [dot] com"):
            self.assertEqual(parse_page(html.replace("River K.", bad), 0).listings[0].name, "")
        for age in ("16-18", "unknown", ""):
            self.assertEqual(parse_page(html.replace("31-40", age), 0).listings[0].name, "")
        self.assertEqual(parse_page(html.replace("31-40", "50+"), 0).listings[0].name, "River K.")

    def test_text_content_preserves_breaks_and_skips_hidden_nodes(self):
        msg = """<p>Hi, <span>Tea &amp; books</span>!</p>
            <p>Second<br/>line<br><br>こんにちは</p>
            <span hidden><span>secret</span></span><span style="display: none">ignored</span>
            <script>alert('not ad text')</script><a class=showemail>ignored</a>"""
        page = parse_page(_html(msg, start=11), 10)
        self.assertEqual(page.listings[0].content, "Hi, Tea & books!\n\nSecond\nline\n\nこんにちは")

    def test_contact_redaction_preserves_following_sentences(self):
        msg = ("Hi at home. Try art+4&#64;e<b>xam</b>ple.org. I draw."
               " My handle is @artist. Or artist [at] site [dot] co [dot] uk.")
        page = parse_page(_html(msg, start=11), 10)
        self.assertEqual(
            page.listings[0].content,
            "Hi at home. Try [email removed]. I draw. My handle is [contact removed]. Or [email removed].",
        )

    def test_only_explicit_empty_search_succeeds(self):
        empty = '<span class=footnote><span class=titlesubsection>0</span> PenpalsNow ads match your requirements.</span>'
        self.assertEqual(parse_page(_QUICK + empty, 0), Page(0, 0, [], None))
        self.assertEqual(parse_page(_html(start=1, total=0, form=""), 0), Page(0, 0, [], None))
        self.assertEqual(parse_page("No matching ads found.", 0), Page(0, 0, [], None))
        with self.assertRaises(ParseError):
            parse_page(empty, 5)
        with self.assertRaises(ParseError):
            parse_page(_QUICK, 0)

    def test_wrong_ranges_and_missing_fields(self):
        html = _html("A", "B", "C", "D", "E")
        for bad in (html.replace("6 - 10", "1 - 5"), html.replace("6 - 10", "6 - 12"),
                    html.replace("ppadvaluemsg", "other", 1), html.replace("6 - 10", "6 - 9")):
            with self.subTest(), self.assertRaises(ParseError):
                parse_page(bad, 5)

    def test_missing_or_invalid_continuation(self):
        for form in ("", _NEXT.replace("POST", "GET"), _NEXT.replace("Next", "Previous"),
                     _NEXT.replace("/do/search.html", "https://example.org/do/search.html"),
                     _NEXT.replace("/do/search.html", "/other"), _NEXT.replace("transfer", "other"),
                     _NEXT.replace('value="10"', 'value="5"')):
            with self.subTest(form=form), self.assertRaises(ParseError):
                parse_page(_html("A", "B", "C", "D", "E", form=form), 5)


if __name__ == "__main__":
    unittest.main()
