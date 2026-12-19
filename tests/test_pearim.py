"""טסטים לפערים v2. הרצה: python -m unittest discover -s tests -v"""
import os
import pathlib
import sys
import tempfile
import time
import unittest
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import main as main_mod
from pearim import build, cluster, fetch, llm, render


def item(id_, source, title, summary="", published=1000.0):
    return {"id": id_, "source": source, "title": title, "summary": summary,
            "url": f"https://example.com/{id_}", "published": published, "text": ""}


class ClusterTests(unittest.TestCase):
    def test_min_two_sources_by_default(self):
        items = [
            item("a", "ערוץ א", "הפסקת חשמל גדולה בגוש דן הלילה", "תקלה בתחנת משנה", 1000),
            item("b", "ערוץ ב", "הפסקת חשמל בגוש דן בעקבות תקלה", "תחנת משנה קרסה", 2000),
            item("c", "ערוץ ג", "מזג האוויר: גשם בצפון מחר", "גשם קל", 2000),
        ]
        stories = cluster.group(items)
        self.assertEqual(len(stories), 1)
        self.assertEqual({i["source"] for i in stories[0]["items"]},
                         {"ערוץ א", "ערוץ ב"})

    def test_latest_per_source_wins(self):
        items = [
            item("a1", "ערוץ א", "הפסקת חשמל בגוש דן מאה אלף בתים", "תקלה", 1000),
            item("a2", "ערוץ א", "הפסקת חשמל בגוש דן מאה וחמישים אלף בתים", "תקלה עודכן", 3000),
            item("b1", "ערוץ ב", "הפסקת חשמל בגוש דן בתים רבים בחושך", "תקלה", 2000),
        ]
        stories = cluster.group(items)
        self.assertEqual(len(stories), 1)
        kept = {i["source"]: i["id"] for i in stories[0]["items"]}
        self.assertEqual(kept["ערוץ א"], "a2")

    def test_bridge_item_does_not_chain_two_stories(self):
        # רגרסיה 2026-12-19: כתבת גשר אחת הדביקה סיפורים שונים
        # למגה-אשכול, וסיפור ההפגנה המרכזי נעלם מהאתר.
        items = [
            item("a1", "ערוץ א", "אלפא בטא גמא דלתא אפסילון", "", 1000),
            item("a2", "ערוץ ב", "אלפא בטא גמא דלתא אפסילון", "", 1000),
            item("c1", "ערוץ ג", "אטא טטא יוטא קפא למדא", "", 1000),
            item("c2", "ערוץ ד", "אטא טטא יוטא קפא למדא", "", 1000),
            item("br", "ערוץ ה",
                 "אלפא בטא גמא דלתא אפסילון אטא טטא יוטא קפא למדא", "", 1000),
        ]
        stories = cluster.group(items)
        for s in stories:
            sources = {i["source"] for i in s["items"]}
            self.assertFalse({"ערוץ א", "ערוץ ג"} <= sources,
                             "שני הסיפורים נדבקו לאשכול אחד")

    def test_common_words_alone_do_not_cluster(self):
        # מילים שמופיעות כמעט בכל כתבה לא מעידות על אותו סיפור.
        items = [
            item(f"f{k}", f"ערוץ {k}", f"נתניהו והממשלה נושא{k} דבר{k}",
                 f"פרט{k} נוסף{k}", 1000)
            for k in range(20)
        ]
        items += [
            item("x", "ערוץ א", "נתניהו והממשלה בהפגנה בקפלן",
                 "המשטרה נערכה בכוחות מתוגברים", 1000),
            item("y", "ערוץ ב", "נתניהו והממשלה בדיון תקציב",
                 "האוצר הציג תוכנית כלכלית חדשה", 1000),
        ]
        stories = cluster.group(items)
        for s in stories:
            sources = {i["source"] for i in s["items"]}
            self.assertFalse({"ערוץ א", "ערוץ ב"} <= sources)

    def test_story_id_changes_when_content_updates(self):
        base = [
            item("a", "ערוץ א", "הפסקת חשמל בגוש דן הלילה", "מאה אלף", 1000),
            item("b", "ערוץ ב", "הפסקת חשמל בגוש דן הלילה", "מאה אלף", 1000),
        ]
        changed = [dict(base[0], summary="מאה וחמישים אלף"), base[1]]
        self.assertNotEqual(cluster.group(base)[0]["id"],
                            cluster.group(changed)[0]["id"])


class FetchTests(unittest.TestCase):
    def test_parse_rss_and_canonical_id(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <rss><channel><item><title>  כותרת &amp; עוד </title>
        <link>https://example.com/story?utm_source=x&amp;id=7</link>
        <description>&lt;p&gt;תקציר&lt;/p&gt;</description>
        <pubDate>Thu, 17 Dec 2026 20:00:00 GMT</pubDate></item></channel></rss>""".encode("utf-8")
        items = fetch.parse_feed(xml, "מקור", now=2_000_000_000)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://example.com/story?id=7")
        self.assertEqual(items[0]["summary"], "תקציר")
        self.assertEqual(items[0]["id"],
                         fetch.item_id("https://example.com/story?id=7&utm_medium=y"))

    def test_parse_atom(self):
        xml = """<?xml version="1.0" encoding="UTF-8"?>
        <feed xmlns="http://www.w3.org/2005/Atom"><entry>
        <title>Atom story</title>
        <link rel="alternate" href="https://example.com/atom1"/>
        <summary>Summary here</summary>
        <published>2026-12-17T20:00:00Z</published>
        </entry></feed>"""
        items = fetch.parse_feed(xml, "מקור", now=2_000_000_000)
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["url"], "https://example.com/atom1")
        self.assertEqual(items[0]["summary"], "Summary here")

    def test_future_date_clamped(self):
        xml = """<rss><channel><item><title>t</title>
        <link>https://example.com/f</link>
        <pubDate>Thu, 17 Dec 2099 20:00:00 GMT</pubDate></item></channel></rss>""".encode("utf-8")
        items = fetch.parse_feed(xml, "מקור", now=1_700_000_000)
        self.assertEqual(items[0]["published"], 1_700_000_000)


class ValueTests(unittest.TestCase):
    def test_numbers_normalized(self):
        self.assertEqual(build.numbers_in("100 אלף בתים"), [(100000.0, False)])
        self.assertEqual(build.numbers_in("1.5 מיליון"), [(1500000.0, False)])
        self.assertEqual(build.numbers_in("2 מיליארד שקלים"), [(2000000000.0, False)])
        self.assertEqual(build.numbers_in("עלייה של 5 אחוזים"), [(5.0, True)])
        self.assertEqual(build.numbers_in("1,200 איש"), [(1200.0, False)])

    def test_numeric_value_must_appear_in_quote(self):
        self.assertTrue(build.value_supported("100 אלף", "כ-100,000 בתים בחושך"))
        self.assertFalse(build.value_supported("150 אלף", "כ-100 אלף בתים בחושך"))
        self.assertTrue(build.value_supported("5%", "עלייה של 5 אחוזים"))
        self.assertFalse(build.value_supported("5%", "חמישה בתים נפגעו, 5 במספר"))

    def test_textual_value_support(self):
        self.assertTrue(build.value_supported("תקלה", "בעקבות תקלה בתחנת משנה"))
        self.assertFalse(build.value_supported("עד הבוקר", "הפסקת החשמל נמשכת"))
        self.assertFalse(build.value_supported("3 הרוגים", "3 פצועים פונו לבית החולים"))

    def test_gap_detection(self):
        # הכלה אינה פער
        self.assertTrue(build.values_compatible("תקלה", "תקלה בתחנת משנה"))
        # אותם מספרים, תיאור שונה לגמרי: פער
        self.assertFalse(build.values_compatible("3 הרוגים", "3 פצועים"))
        # כל המספרים נספרים, לא רק הראשון
        self.assertFalse(build.values_compatible("100 אלף בתים, 20 רחובות",
                                                 "100 אלף בתים, 30 רחובות"))
        # גרסה מפורטת יותר של אותו נתון: לא פער
        self.assertTrue(build.values_compatible("100 אלף בתים",
                                                "100 אלף בתים, 20 רחובות"))
        self.assertTrue(build.values_compatible("100 אלף", "100,000"))
        self.assertFalse(build.values_compatible("100 אלף", "150 אלף"))


class NumberBoundaryTests(unittest.TestCase):
    """באג שנמצא בסקירה: "3" נחשב מוכל בתוך "13"."""

    def test_value_not_supported_by_longer_number(self):
        self.assertFalse(build.value_supported("3 הרוגים", "נמסר על 13 הרוגים בפיגוע"))
        self.assertFalse(build.value_supported("2", "נפצעו 25 בני אדם"))
        self.assertFalse(build.value_supported("1.5", "11.5 מיליון"))

    def test_value_still_supported_when_exact(self):
        self.assertTrue(build.value_supported("13 הרוגים", "נמסר על 13 הרוגים בפיגוע"))
        self.assertTrue(build.value_supported("כ-100 אלף", "כ-100 אלף בתים בחושך"))
        self.assertTrue(build.value_supported("הרוגים", "וההרוגים פונו"))

    def test_different_numbers_are_a_gap(self):
        self.assertFalse(build.values_compatible("3 הרוגים", "13 הרוגים"))
        self.assertFalse(build.values_compatible("100 אלף", "1100 אלף"))
        self.assertFalse(build.values_compatible("5", "50"))

    def test_same_fact_still_compatible(self):
        self.assertTrue(build.values_compatible("תקלה", "תקלה בתחנת משנה"))
        self.assertTrue(build.values_compatible("120 אלף", "120 אלף בתים"))


class SameLabelTests(unittest.TestCase):
    """הערך מועתק מהכתבה; התווית same יכולה רק לאחד, לא ליצור פער."""

    def c(self, value, same=None):
        d = {"value": value}
        if same:
            d["same"] = same
        return d

    def test_same_label_merges_different_wording(self):
        self.assertTrue(build.claims_agree(self.c("נהרגו שלושה", "3 הרוגים"),
                                           self.c("3 הרוגים", "3 הרוגים")))

    def test_without_label_different_wording_is_gap(self):
        self.assertFalse(build.claims_agree(self.c("נהרגו שלושה"),
                                            self.c("3 הרוגים")))

    def test_label_cannot_hide_different_numbers(self):
        self.assertFalse(build.claims_agree(self.c("3 הרוגים", "הרוגים"),
                                            self.c("13 הרוגים", "הרוגים")))

    def test_label_cannot_create_gap(self):
        self.assertTrue(build.claims_agree(self.c("100 אלף", "א"),
                                           self.c("100 אלף", "ב")))

    def test_verbatim_value_passes_and_render_keeps_own_words(self):
        story = {"id": "s1", "title": "כותרת", "section": "חדשות", "items": [
            item("a", "ערוץ א", "תאונה", "בתאונה נהרגו שלושה אנשים", 1000),
            item("b", "ערוץ ב", "תאונה", "3 הרוגים בתאונה הקשה", 1001),
        ]}
        claims = [
            {"item_id": "a", "field": "dead", "value": "נהרגו שלושה",
             "same": "3 הרוגים", "quote": "בתאונה נהרגו שלושה אנשים"},
            {"item_id": "b", "field": "dead", "value": "3 הרוגים",
             "same": "3 הרוגים", "quote": "3 הרוגים בתאונה הקשה"},
        ]
        s = build.verify(story, [{"key": "dead", "label": "הרוגים"}], claims)
        self.assertEqual(s["dropped"], [])
        self.assertFalse(s["gaps"]["dead"])
        vals = render._field_values(s, s["fields"][0])
        self.assertEqual(len(vals), 1)
        self.assertEqual(vals[0][0], "נהרגו שלושה / 3 הרוגים")


class BuildTests(unittest.TestCase):
    def story(self):
        return {"id": "s1", "title": "כותרת", "section": "חדשות", "items": [
            item("a", "ערוץ א", "הפסקת חשמל", "100 אלף בתים ללא חשמל", 1000),
            item("b", "ערוץ ב", "הפסקת חשמל", "150 אלף בתים ללא חשמל", 1000),
        ]}

    def test_verify_drops_bad_claims(self):
        fields = [{"key": "homes", "label": "בתים"}]
        claims = [
            {"item_id": "a", "field": "homes", "value": "100 אלף",
             "quote": "100 אלף בתים ללא חשמל"},
            {"item_id": "b", "field": "homes", "value": "200 אלף",
             "quote": "150 אלף בתים ללא חשמל"},          # ערך לא נתמך
            {"item_id": "b", "field": "homes", "value": "150 אלף",
             "quote": "ציטוט שלא קיים"},                   # ציטוט לא קיים
            {"item_id": "zz", "field": "homes", "value": "1", "quote": "x"},
            {"item_id": "a", "field": "homes"},             # מבנה שגוי
            "לא מילון",
        ]
        s = build.verify(self.story(), fields, claims)
        self.assertEqual(s["table"]["a"]["homes"]["value"], "100 אלף")
        self.assertNotIn("homes", s["table"]["b"])
        reasons = {d["reason"] for d in s["dropped"]}
        self.assertEqual(reasons, {"value_not_supported", "quote_not_found",
                                   "unknown_item_or_field"})

    def test_malformed_model_reply_skips_not_crashes(self):
        def bad_llm(prompt, exclude=None):
            return {"stories": [{"story_id": "s1", "fields": "לא רשימה",
                                 "claims": [None, 42, {"x": 1}],
                                 "exclude": "לא רשימה", "title": 5}]}, "fake"
        result = build.extract([self.story()], bad_llm)
        self.assertEqual(len(result["stories"]), 1)
        self.assertEqual(result["stories"][0]["fields"], [])

        def garbage_llm(prompt, exclude=None):
            return ["לא", "מילון"], "fake"
        result = build.extract([self.story()], garbage_llm)
        self.assertEqual(result["stories"], [])
        self.assertEqual(result["stats"]["skipped_malformed"], 1)

    def test_double_check_uses_different_provider(self):
        calls = []

        def fake(prompt, exclude=None):
            calls.append(exclude)
            if "הסיפורים:" in prompt:
                return {"stories": [{
                    "story_id": "s1", "title": "t", "section": "חדשות",
                    "exclude": [],
                    "fields": [{"key": "homes", "label": "בתים"}],
                    "claims": [
                        {"item_id": "a", "field": "homes", "value": "100 אלף",
                         "quote": "100 אלף בתים ללא חשמל"},
                        {"item_id": "b", "field": "homes", "value": "150 אלף",
                         "quote": "150 אלף בתים ללא חשמל"}]}]}, "provider-a"
            return {"results": [{"i": 0, "ok": "yes"}, {"i": 1, "ok": "yes"}]}, "provider-b"

        result = build.extract([self.story()], fake, double_check=True)
        self.assertEqual(calls, [None, "provider-a"])  # הבדיקה החריגה את המחלץ
        self.assertEqual(result["stories"][0]["check_status"], "done:provider-b")
        self.assertEqual(result["stories"][0]["gap_count"], 1)


class LlmTests(unittest.TestCase):
    def test_parse_fenced_and_trailing_text(self):
        self.assertEqual(llm._parse('```json\n{"a": 1}\n```\nהסבר'), {"a": 1})
        self.assertEqual(llm._parse('הנה: {"a": {"b": 2}} סוף'), {"a": {"b": 2}})
        with self.assertRaises(ValueError):
            llm._parse("אין כאן JSON")


class MainTests(unittest.TestCase):
    def test_merge_updates_same_id(self):
        now = 10_000.0
        known = [item("a", "ערוץ א", "ישן", "100 אלף", 9000)]
        new = [item("a", "ערוץ א", "מעודכן", "150 אלף", 9500)]
        merged = main_mod.merge_items(known, new, now, 24 * 3600)
        self.assertEqual(len(merged), 1)
        self.assertEqual(merged[0]["summary"], "150 אלף")

    def test_demo_end_to_end(self):
        with tempfile.TemporaryDirectory() as tmp:
            code = main_mod.main(demo=True, site_dir=os.path.join(tmp, "site"))
            self.assertEqual(code, 0)
            with open(os.path.join(tmp, "site", "index.html"),
                      encoding="utf-8") as f:
                index = f.read()
            self.assertIn("הפסקת חשמל רחבה", index)
            self.assertIn('name="description"', index)
            pages = os.listdir(os.path.join(tmp, "site", "s"))
            self.assertEqual(len(pages), 1)
            with open(os.path.join(tmp, "site", "s", pages[0]),
                      encoding="utf-8") as f:
                story_html = f.read()
            # ציטוט גלוי בדף, והטענות הפסולות לא מופיעות כערכים
            self.assertIn('class="quote"', story_html)
            self.assertIn("100 אלף בתים בחושך", story_html)
            self.assertNotIn("200 אלף", story_html)
            self.assertTrue(os.path.exists(os.path.join(tmp, "site", "about.html")))


    def test_all_feeds_failed_exit_2(self):
        orig = fetch.fetch_all
        fetch.fetch_all = lambda *a, **k: ([], ["x: down"],
                                           {"feeds_total": 3, "feeds_ok": 0,
                                            "feeds_failed": 3})
        try:
            with tempfile.TemporaryDirectory() as tmp:
                code = main_mod.main(data_dir=os.path.join(tmp, "data"),
                                     site_dir=os.path.join(tmp, "site"))
                self.assertEqual(code, 2)
                self.assertFalse(os.path.exists(os.path.join(tmp, "site")))
        finally:
            fetch.fetch_all = orig

    def test_all_providers_failed_exit_3(self):
        now = time.time()
        items = [
            item("a", "ערוץ א", "הפסקת חשמל גדולה בגוש דן הלילה", "תקלה", now - 60),
            item("b", "ערוץ ב", "הפסקת חשמל בגוש דן בעקבות תקלה", "תקלה", now - 30),
        ]
        orig_fetch, orig_ask = fetch.fetch_all, llm.ask_json
        fetch.fetch_all = lambda *a, **k: (items, [], {"feeds_total": 3,
                                                       "feeds_ok": 3,
                                                       "feeds_failed": 0})

        def boom(prompt, exclude=None):
            raise RuntimeError("כל הספקים נכשלו")
        llm.ask_json = boom
        try:
            with tempfile.TemporaryDirectory() as tmp:
                code = main_mod.main(data_dir=os.path.join(tmp, "data"),
                                     site_dir=os.path.join(tmp, "site"))
                self.assertEqual(code, 3)
                self.assertFalse(os.path.exists(os.path.join(tmp, "site")))
        finally:
            fetch.fetch_all, llm.ask_json = orig_fetch, orig_ask


class RenderTests(unittest.TestCase):
    def test_israel_dst(self):
        # יולי: שעון קיץ UTC+3. 10:00 UTC = 13:00 בישראל.
        ts = datetime(2026, 7, 1, 10, 0, tzinfo=timezone.utc).timestamp()
        self.assertEqual(render.hhmm(ts), "13:00")
        # ינואר: UTC+2.
        ts = datetime(2026, 1, 1, 10, 0, tzinfo=timezone.utc).timestamp()
        self.assertEqual(render.hhmm(ts), "12:00")

    def test_old_story_pages_cleaned(self):
        with tempfile.TemporaryDirectory() as tmp:
            site = os.path.join(tmp, "site")
            static = os.path.join(os.path.dirname(os.path.dirname(
                os.path.abspath(__file__))), "static")
            os.makedirs(os.path.join(site, "s"))
            stale = os.path.join(site, "s", "old.html")
            pathlib.Path(stale).write_text("old")
            render.write_site([], site, static)
            self.assertFalse(os.path.exists(stale))
            self.assertTrue(os.path.exists(os.path.join(site, "index.html")))


if __name__ == "__main__":
    unittest.main()
