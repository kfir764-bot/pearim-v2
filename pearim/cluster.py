"""קיבוץ כתבות לסיפורים בקוד בלבד, לפי מילים משותפות. בלי LLM ובלי עלות.

שיפורים מול הגרסה הראשונה:
- ברירת המחדל היא 2 מקורות לפחות (יש רק 3 פידים פעילים).
- מכל ערוץ נשמרת הכתבה האחרונה, לא הראשונה — תיקונים ועדכונים נכנסים.
- מזהה הסיפור כולל טביעת אצבע של תוכן הכתבות, כדי שעדכון כתבה יגרום
  לחילוץ מחדש ולא יוגש מהמטמון הישן.
- מילים שמופיעות ברוב הכתבות (למשל שם של פוליטיקאי ביום עמוס) לא
  נספרות כדמיון, כדי לצמצם מיזוגים שגויים.
"""
import hashlib
import re
from collections import Counter

NIQQUD = re.compile(r"[\u0591-\u05C7]")
WORD = re.compile(r"[\u05D0-\u05EAa-zA-Z0-9]+")
PREFIXES = "והבלמשכ"
STOP = set("""של את על עם זה זו גם לא כי אם או אך הוא היא הם הן אני אנחנו יש אין היה היו
יהיה כל עוד רק אחרי לפני בין תוך אל מה מי כך כמו אבל בו בה לו לה להם שלו שלה שלהם
אחד אחת שני שתי היום אתמול מחר הלילה הבוקר יותר פחות מאוד כבר עכשיו נגד דרך כדי
אמר אמרה אומר לפי בעקבות לאחר במהלך כאשר אולם למרות אצל מן זו זהו זאת""".split())

MIN_SHARED = 3        # לפחות 3 מילים משותפות
MIN_OVERLAP = 0.22    # ולפחות 22% מהמילים של הכתבה הקצרה
TITLE_SHARED = 2      # או 2 מילים משותפות בכותרות עצמן
TITLE_OVERLAP = 0.25  # שהן לפחות רבע מהכותרת הקצרה
MAX_HOURS = 18        # כתבות בהפרש של עד 18 שעות
COMMON_RATIO = 0.6    # מילה שמופיעה ביותר מ-60% מהכתבות לא מעידה על דמיון


def _stem(word):
    if len(word) > 3 and word[0] in PREFIXES:
        word = word[1:]
        if len(word) > 3 and word[0] == "ה":  # "וה", "בה", "שה"
            word = word[1:]
    return word


def tokens(text):
    out = set()
    for w in WORD.findall(NIQQUD.sub("", text or "")):
        w = _stem(w.lower())
        if len(w) >= 2 and w not in STOP:
            out.add(w)
    return out


def fingerprint(item):
    raw = item.get("title", "") + "\n" + item.get("summary", "") + "\n" + item.get("text", "")
    return hashlib.sha1(raw.encode("utf-8")).hexdigest()[:8]


def group(items, min_sources=2):
    """מקבץ כתבות לסיפורים. מחזיר רשימת סיפורים ממוינת מהעדכני לישן."""
    toks = [tokens(it["title"] + " " + it.get("summary", "")[:600]) for it in items]
    title_toks = [tokens(it["title"]) for it in items]
    if len(items) >= 8:
        df = Counter()
        for t in toks:
            df.update(t)
        common = {w for w, c in df.items() if c > COMMON_RATIO * len(items)}
        if common:
            toks = [t - common for t in toks]

    parent = list(range(len(items)))

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i in range(len(items)):
        for j in range(i + 1, len(items)):
            a, b = items[i], items[j]
            if a["source"] == b["source"]:
                continue
            if abs(a["published"] - b["published"]) > MAX_HOURS * 3600:
                continue
            shared = len(toks[i] & toks[j])
            small = min(len(toks[i]), len(toks[j])) or 1
            t_shared = len(title_toks[i] & title_toks[j])
            t_small = min(len(title_toks[i]), len(title_toks[j])) or 1
            if (shared >= MIN_SHARED and shared / small >= MIN_OVERLAP) or \
               (t_shared >= TITLE_SHARED and t_shared / t_small >= TITLE_OVERLAP
                    and shared >= MIN_SHARED):
                parent[find(i)] = find(j)

    groups = {}
    for i, it in enumerate(items):
        groups.setdefault(find(i), []).append(it)

    stories = []
    for members in groups.values():
        per_source = {}
        for it in sorted(members, key=lambda x: x["published"]):
            per_source[it["source"]] = it  # כתבה אחת לכל ערוץ: האחרונה
        if len(per_source) < min_sources:
            continue
        members = sorted(per_source.values(), key=lambda x: x["published"])
        # v3: שינוי בהנחיית החילוץ ובזיהוי פערים מהותיים — חילוץ מחדש.
        sid_src = "v3|" + "|".join(sorted(f"{i['id']}:{fingerprint(i)}" for i in members))
        sid = hashlib.sha1(sid_src.encode("utf-8")).hexdigest()[:10]
        stories.append({
            "id": sid,
            "items": members,
            "title": members[-1]["title"],
            "section": "חדשות",
            "latest": max(i["published"] for i in members),
        })
    stories.sort(key=lambda s: -s["latest"])
    return stories
