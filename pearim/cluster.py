"""קיבוץ כתבות לסיפורים בקוד בלבד, לפי מילים משותפות. בלי LLM ובלי עלות.

שיפורים מול הגרסה הראשונה:
- ברירת המחדל היא 2 מקורות לפחות.
- מכל ערוץ נשמרת הכתבה האחרונה, לא הראשונה — תיקונים ועדכונים נכנסים.
- מזהה הסיפור כולל טביעת אצבע של תוכן הכתבות, כדי שעדכון כתבה יגרום
  לחילוץ מחדש ולא יוגש מהמטמון הישן.

תיקון 2026-12-19 (סיפור ההפגנה נעלם): הקיבוץ הקודם היה שרשור
single-linkage על מילים משותפות לא משוקללות. ביום עמוס מילים כמו
"נתניהו"/"ממשלה" חיברו סיפורים לא קשורים למגה-אשכול אחד של 13 ערוצים,
ובתוכו הכתבה האחרונה של כל ערוץ דרסה את כתבת ההפגנה שלו — הסיפור
המרכזי פשוט לא הגיע לחילוץ. עכשיו:
- דמיון משוקלל IDF: מילה שמופיעה בהרבה כתבות שווה פחות.
- קשת בין שתי כתבות דורשת גם לפחות 2 מילים מבחינות (נדירות יחסית).
- מיזוג אשכולות רק אם הדמיון הממוצע ביניהם מספיק וגם חלק ניכר
  מהזוגות החוצים הם קשתות בעצמם — כתבת גשר אחת לא מדביקה שני
  סיפורים שונים.
נמדד על נתוני 18/12: במקום מגה-אשכול אחד, סיפור ההפגנה יצא אשכול
קוהרנטי של 9 ערוצים, ושאר הסיפורים המרכזיים נפרדו זה מזה.
"""
import hashlib
import math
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
MIN_SIM = 0.35        # דמיון IDF משוקלל (הכלה של הכתבה הקלה יותר)
MIN_RARE = 2          # לפחות 2 מילים מבחינות משותפות
RARE_RATIO = 0.03     # מילה מבחינה: מופיעה בעד 3% מהכתבות (או 8, הגדול)
MERGE_AVG_SIM = 0.15  # דמיון ממוצע מינימלי בין אשכולות שמתמזגים
MERGE_EDGE_FRAC = 0.4  # וגם לפחות 40% מהזוגות החוצים הם קשתות
MAX_HOURS = 18        # כתבות בהפרש של עד 18 שעות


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
    n = len(items)
    toks = [tokens(it["title"] + " " + it.get("summary", "")[:600]) for it in items]
    df = Counter()
    for t in toks:
        df.update(t)
    weight = {w: math.log(1 + n / c) for w, c in df.items()}
    wsum = [sum(weight[w] for w in t) or 1.0 for t in toks]
    rare_max = max(8, RARE_RATIO * n)

    sims = {}
    edges = []
    for i in range(n):
        for j in range(i + 1, n):
            a, b = items[i], items[j]
            if a["source"] == b["source"]:
                continue
            if abs(a["published"] - b["published"]) > MAX_HOURS * 3600:
                continue
            shared = toks[i] & toks[j]
            if len(shared) < MIN_SHARED:
                continue
            sim = sum(weight[w] for w in shared) / min(wsum[i], wsum[j])
            if sim < MERGE_AVG_SIM / 2:
                continue  # חלש מכדי להשפיע על ממוצע מיזוג; לא שומרים
            sims[(i, j)] = sim
            rare = sum(1 for w in shared if df[w] <= rare_max)
            if sim >= MIN_SIM and rare >= MIN_RARE:
                edges.append((sim, i, j))

    parent = list(range(n))
    members = {i: [i] for i in range(n)}

    def find(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    # מיזוג מהקשת החזקה לחלשה, עם בלימת שרשור: שני אשכולות מתמזגים
    # רק אם הם דומים כמכלול, לא בגלל זוג כתבות אחד שמחבר ביניהם.
    for _sim, i, j in sorted(edges, reverse=True):
        ri, rj = find(i), find(j)
        if ri == rj:
            continue
        total = count = edge_count = 0
        for x in members[ri]:
            for y in members[rj]:
                if items[x]["source"] == items[y]["source"]:
                    continue
                s = sims.get((x, y) if x < y else (y, x), 0.0)
                total += s
                count += 1
                edge_count += s >= MIN_SIM
        if count and (total / count < MERGE_AVG_SIM
                      or edge_count / count < MERGE_EDGE_FRAC):
            continue
        parent[ri] = rj
        members[rj] += members.pop(ri)

    groups = {}
    for i, it in enumerate(items):
        groups.setdefault(find(i), []).append(it)

    stories = []
    for mem in groups.values():
        per_source = {}
        for it in sorted(mem, key=lambda x: x["published"]):
            per_source[it["source"]] = it  # כתבה אחת לכל ערוץ: האחרונה
        if len(per_source) < min_sources:
            continue
        mem = sorted(per_source.values(), key=lambda x: x["published"])
        # v3: שינוי בהנחיית החילוץ ובזיהוי פערים מהותיים — חילוץ מחדש.
        sid_src = "v3|" + "|".join(sorted(f"{i['id']}:{fingerprint(i)}" for i in mem))
        sid = hashlib.sha1(sid_src.encode("utf-8")).hexdigest()[:10]
        stories.append({
            "id": sid,
            "items": mem,
            "title": mem[-1]["title"],
            "section": "חדשות",
            "latest": max(i["published"] for i in mem),
        })
    stories.sort(key=lambda s: -s["latest"])
    return stories
