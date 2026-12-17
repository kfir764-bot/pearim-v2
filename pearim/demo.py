"""נתוני דוגמה לבדיקה בלי אינטרנט ובלי מפתח. הכתבות והערוצים בדויים.

הדמו מדגים גם את הפסילות: טענה עם ציטוט שלא קיים בכתבה, וטענה עם
ציטוט אמיתי אבל ערך שלא נתמך בו — שתיהן חייבות להיפסל באימות.
"""
import json
import time

now = time.time()
ITEMS = [
    {"id": "a1", "source": "ערוץ א", "title": "הפסקת חשמל ענקית: כ-100 אלף בתים בחושך", "summary": "תקלה בתחנת משנה גרמה להפסקת חשמל בגוש דן. לפי חברת החשמל החשמל יחזור עד חצות.", "url": "https://example.com/a1", "published": now - 9000, "text": ""},
    {"id": "b1", "source": "ערוץ ב", "title": "עומס חריג ברשת הפיל את החשמל במרכז", "summary": "כ-150 אלף בתים נותרו ללא חשמל בגוש דן אחרי עומס חריג ברשת. הפסקת החשמל נמשכת.", "url": "https://example.com/b1", "published": now - 8600, "text": ""},
    {"id": "c1", "source": "ערוץ ג", "title": "120 אלף בתים ללא חשמל בגוש דן", "summary": "הפסקת חשמל בעקבות תקלה בתחנת משנה. החשמל צפוי לחזור בשעות הקרובות.", "url": "https://example.com/c1", "published": now - 8200, "text": ""},
    {"id": "d1", "source": "ערוץ ד", "title": "הפסקת חשמל במרכז הארץ", "summary": "בעקבות תקלה בתחנת משנה, אלפי בתים בגוש דן ללא חשמל. החשמל יחזור מחר בבוקר.", "url": "https://example.com/d1", "published": now - 7900, "text": ""},
    {"id": "x1", "source": "ערוץ א", "title": "מזג האוויר: גשם בצפון", "summary": "גשם קל צפוי מחר בצפון הארץ.", "url": "https://example.com/x1", "published": now - 5000, "text": ""},
    {"id": "y1", "source": "ערוץ ב", "title": "ליגת העל: מכבי ניצחה 2-0", "summary": "מכבי ניצחה במשחק הערב.", "url": "https://example.com/y1", "published": now - 4000, "text": ""},
]

CLAIMS = [
    {"item_id": "a1", "field": "homes", "value": "כ-100 אלף", "quote": "כ–100 אלף בתים בחושך"},  # מקף אחר: עובר
    {"item_id": "a1", "field": "cause", "value": "תקלה בתחנת משנה", "quote": "תקלה בתחנת משנה"},
    {"item_id": "a1", "field": "back", "value": "עד חצות", "quote": "החשמל יחזור עד חצות"},
    {"item_id": "b1", "field": "homes", "value": "כ-150 אלף", "quote": "כ-150 אלף בתים נותרו ללא חשמל"},
    {"item_id": "b1", "field": "cause", "value": "עומס חריג ברשת", "quote": "עומס חריג ברשת"},
    # ציטוט אמיתי, אבל הערך לא נתמך בו: חייב להיפסל בבדיקת הערך.
    {"item_id": "b1", "field": "back", "value": "עד הבוקר", "quote": "הפסקת החשמל נמשכת"},
    {"item_id": "c1", "field": "homes", "value": "120 אלף", "quote": "120 אלף בתים ללא חשמל"},
    {"item_id": "c1", "field": "cause", "value": "תקלה בתחנת משנה", "quote": "תקלה בתחנת משנה"},
    {"item_id": "c1", "field": "back", "value": "בשעות הקרובות", "quote": "צפוי לחזור בשעות הקרובות"},
    # ערך מוכל בערכי האחרים: לא פער בפני עצמו.
    {"item_id": "d1", "field": "cause", "value": "תקלה", "quote": "בעקבות תקלה בתחנת משנה"},
    {"item_id": "d1", "field": "back", "value": "מחר בבוקר", "quote": "החשמל יחזור מחר בבוקר"},
    # ציטוט שלא קיים בכתבה: חייב להיפסל בבדיקת הציטוט.
    {"item_id": "d1", "field": "homes", "value": "200 אלף", "quote": "200 אלף בתים ללא חשמל"},
]


def fake_llm(prompt, exclude=None):
    if "הסיפורים:" in prompt:
        data = json.loads(prompt.split("הסיפורים:", 1)[1])
        return {"stories": [{
            "story_id": s["story_id"],
            "title": "הפסקת חשמל רחבה במרכז הארץ",
            "section": "חדשות בארץ",
            "exclude": [],
            "fields": [{"key": "homes", "label": "בתים ללא חשמל"},
                       {"key": "cause", "label": "סיבה"},
                       {"key": "back", "label": "חזרה צפויה"}],
            "claims": CLAIMS} for s in data]}, "demo"
    if "בדוק כל זוג" in prompt:
        return {"results": [{"i": i, "ok": "yes"}
                            for i in range(prompt.count("| ציטוט:"))]}, "demo-checker"
    raise ValueError("unexpected prompt")
