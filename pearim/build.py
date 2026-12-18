"""חילוץ עובדות ואימות כל טענה מול הטקסט המקורי.

כללי העל:
1. טענה שהקוד לא מוצא את הציטוט שלה בכתבה — לא מוצגת.
2. גם הערך עצמו חייב להיות נתמך בציטוט: מספר בערך חייב להופיע בציטוט
   (אחרי נרמול אלף/מיליון/מיליארד/אחוז), וערך טקסטואלי חייב להיות
   מוכל בציטוט או לחפוף אותו כמעט לגמרי.
3. תשובת מודל במבנה שגוי מדלגת על סיפור/טענה — היא לא מפילה ריצה.
4. בדיקה שנייה, כשמופעלת, רצה רק על ספק שונה מזה שחילץ.
"""
import json
import re
from collections import Counter

BATCH = 6  # כמה סיפורים בבקשה אחת
SECTIONS = {"פוליטיקה", "ביטחון", "כלכלה", "חדשות בארץ", "עולם", "אחר"}

EXTRACT_PROMPT = """לפניך כמה סיפורי חדשות. בכל סיפור יש כתבות מערוצים ישראליים שונים על אותו אירוע.
לכל סיפור:
1. כתוב כותרת קצרה, עובדתית וניטרלית, בלי שיפוט ובלי מילים טעונות, ובחר מדור. אל תשתמש במילים "טעה", "טעות", "שקר", "סתירה", "תיקן" או "תיקון". כשערוצים מדווחים אחרת, כתוב "גרסה שונה" או "עודכן ב-".
2. בחר עד 4 עובדות מהותיות שאפשר להשוות בין הכתבות: מספרים, זהות המעורבים, מקום, סיבה, מי אחראי, תוצאה ומה יקרה הלאה. אל תבחר עובדות טכניות כמו ניסוח הייחוס למקור ("לפי X דווח" מול "ב-X דווח"), שעת פרסום או הבדלי ניסוח בלבד — פער מעניין אותנו רק כשהעובדה עצמה שונה.
3. לכל כתבה ולכל עובדה שהכתבה מציינת:
   - "quote": ציטוט מהכתבה שהועתק אות באות, בלי לשנות, להוסיף או להשמיט אף אות.
   - "value": המילים הקצרות מתוך הציטוט שאומרות את העובדה, מועתקות אות באות מהציטוט (למשל "3 הרוגים" או "נהרגו שלושה"). אל תנסח מחדש, אל תתרגם מספרים ואל תאחד ניסוחים בשדה הזה.
   - "same": תווית קצרה ומנורמלת לעובדה. אם שני ערוצים מדווחים את אותה עובדה בניסוח שונה, תן להם בדיוק את אותה תווית (למשל "3 הרוגים" לשניהם). אם העובדה שונה, תן תווית שונה.
4. אם כתבה לא מציינת עובדה, אל תחזיר עבורה כלום. אסור לנחש ואסור להשלים.
אם כתבה מסוימת עוסקת באירוע אחר, השמט אותה ("exclude").

החזר JSON בלבד:
{{"stories":[{{"story_id":"...","title":"...","section":"פוליטיקה|ביטחון|כלכלה|חדשות בארץ|עולם|אחר","exclude":["item_id"],"fields":[{{"key":"f1","label":"..."}}],"claims":[{{"item_id":"...","field":"f1","value":"...","same":"...","quote":"..."}}]}}]}}

הסיפורים:
{stories}"""

CHECK_PROMPT = """בדוק כל זוג: האם הציטוט אומר במפורש את הערך? ענה "yes" רק אם כן, בלי להסיק.
החזר JSON בלבד: {{"results":[{{"i":0,"ok":"yes|no"}}]}}

{pairs}"""

NIQQUD = re.compile(r"[\u0591-\u05C7]")
WORD = re.compile(r"[\u05D0-\u05EAa-zA-Z0-9]+")
NUMBER = re.compile(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?")
MULTIPLIERS = {"אלף": 1_000, "אלפים": 1_000, "מיליון": 1_000_000,
               "מיליונים": 1_000_000, "מיליארד": 1_000_000_000,
               "מיליארדים": 1_000_000_000}
VALUE_STOP = {"כ", "כ־", "בערך", "לערך", "כמעט", "עד", "מעל", "יותר", "מ", "של", "את", "ה"}


def norm(s):
    s = NIQQUD.sub("", s or "")
    s = re.sub(r"[\"'״׳“”‘’`]", "", s)
    s = re.sub(r"[‐-―−-]", "-", s)
    return re.sub(r"\s+", " ", s).strip()


def _safe_in(needle, hay):
    """הכלה של טקסט בטקסט, בלי לחתוך מספרים: "3" לא נמצא בתוך "13" או "30".

    אותיות בקצוות מותרות (תחיליות עבריות כמו "וה"), אבל ספרה בקצה של
    המחרוזת המחופשת לא יכולה להיות צמודה לספרה נוספת בטקסט.
    """
    if not needle:
        return False
    start = 0
    while True:
        i = hay.find(needle, start)
        if i < 0:
            return False
        j = i + len(needle)
        before_ok = not (needle[0].isdigit() and i > 0 and (hay[i - 1].isdigit() or hay[i - 1] in ".,"))
        after_ok = not (needle[-1].isdigit() and j < len(hay) and (hay[j].isdigit() or (hay[j] in ".," and j + 1 < len(hay) and hay[j + 1].isdigit())))
        if before_ok and after_ok:
            return True
        start = i + 1


def _tokens(text):
    return [w.lower() for w in WORD.findall(norm(text))]


def numbers_in(text):
    """כל המספרים בטקסט, מנורמלים: '100 אלף' -> 100000, '1,200' -> 1200.

    מחזיר רשימת (ערך, האם_אחוז). מכפיל חל רק כשהמילה מיד אחרי המספר.
    """
    text = norm(text).replace("%", " % ")
    words = re.findall(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?|%|[\u05D0-\u05EAa-zA-Z]+", text)
    out = []
    i = 0
    while i < len(words):
        w = words[i]
        if NUMBER.fullmatch(w):
            value = float(w.replace(",", ""))
            nxt = words[i + 1] if i + 1 < len(words) else ""
            nxt2 = words[i + 2] if i + 2 < len(words) else ""
            if nxt in MULTIPLIERS:
                value *= MULTIPLIERS[nxt]
                i += 1
                nxt = nxt2
            is_percent = nxt in ("%", "אחוז", "אחוזים")
            out.append((value, is_percent))
        i += 1
    return out


def _stem(word):
    if len(word) > 3 and word[0] in "והבלמשכ":
        word = word[1:]
        if len(word) > 3 and word[0] == "ה":
            word = word[1:]
    return word


def _significant_tokens(text):
    """מילים משמעותיות בערך, בלי מספרים ומילות יחס, עם גזירת תחיליות."""
    return [_stem(w) for w in _tokens(text)
            if not w.isdigit() and w not in VALUE_STOP and w not in MULTIPLIERS
            and w not in ("אחוז", "אחוזים") and len(w) >= 2]


def value_supported(value, quote):
    """האם הערך נתמך בציטוט, בבדיקת קוד בלבד."""
    v, q = norm(value), norm(quote)
    if not v or not q:
        return False
    if _safe_in(v, q):
        return True
    v_nums, q_nums = numbers_in(v), numbers_in(q)
    if v_nums:
        # כל מספר בערך חייב להופיע בציטוט, כולל סימון אחוז כשנדרש.
        for num, pct in v_nums:
            if not any(abs(num - qn) < 1e-9 and (not pct or qp)
                       for qn, qp in q_nums):
                return False
        # וגם המילים המשמעותיות בערך צריכות להופיע ברובן בציטוט,
        # כדי ש"3 הרוגים" לא ייתמך בציטוט על "3 פצועים".
        sig = _significant_tokens(v)
        if sig:
            q_toks = set(_tokens(q))
            hits = sum(1 for w in sig if w in q_toks)
            if hits / len(sig) < 0.5:
                return False
        return True
    sig = _significant_tokens(v)
    if not sig:
        return False
    q_toks = set(_tokens(q))
    hits = sum(1 for w in sig if w in q_toks)
    return hits / len(sig) >= 0.8


def values_compatible(a, b):
    """האם שני ערכים לאותה עובדה תואמים (ולכן אין ביניהם פער)."""
    na, nb = norm(a), norm(b)
    if not na or not nb:
        return True
    if na == nb or _safe_in(na, nb) or _safe_in(nb, na):
        return True  # אחד מוכל בשני: "תקלה" מול "תקלה בתחנת משנה" (לא "3" בתוך "13")
    a_nums = [n for n, _ in numbers_in(na)]
    b_nums = [n for n, _ in numbers_in(nb)]
    if a_nums and b_nums:
        if sorted(a_nums) == sorted(b_nums):
            # אותם מספרים, אבל אם התיאור שונה לגמרי ("3 הרוגים"/"3 פצועים")
            # זה פער, לא הסכמה.
            sa, sb = set(_significant_tokens(na)), set(_significant_tokens(nb))
            if sa and sb and not (sa & sb):
                return False
            return True
        # קבוצת מספרים אחת מוכלת בשנייה והתיאור חופף: גרסה מפורטת יותר.
        if set(a_nums) <= set(b_nums) or set(b_nums) <= set(a_nums):
            sa, sb = set(_significant_tokens(na)), set(_significant_tokens(nb))
            if not sa or not sb or (sa & sb):
                return True
        return False
    sa, sb = set(_significant_tokens(na)), set(_significant_tokens(nb))
    if sa and sb:
        if sa <= sb or sb <= sa:
            return True
        # פער מהותי בלבד: חפיפה של חצי מהמילים המשמעותיות היא אותה
        # עובדה בניסוח אחר, לא פער.
        overlap = len(sa & sb) / min(len(sa), len(sb))
        return overlap >= 0.5
    return False


def claims_agree(a, b):
    """האם שתי טענות (מילונים עם value ואולי same) מדווחות את אותה עובדה.

    הקוד משווה את הערכים המקוריים. התווית same של המודל יכולה רק לאחד
    ניסוחים שונים לאותה עובדה ("נהרגו שלושה" / "3 הרוגים"), ולעולם לא
    ליצור פער. וגם כשהתווית זהה, אם בשני הערכים יש מספרים שונים, זה פער.
    """
    if values_compatible(a["value"], b["value"]):
        return True
    sa, sb = norm(a.get("same", "")), norm(b.get("same", ""))
    if not sa or sa != sb:
        return False
    na = sorted(n for n, _ in numbers_in(norm(a["value"])))
    nb = sorted(n for n, _ in numbers_in(norm(b["value"])))
    if na and nb and na != nb:
        return False
    return True


def item_text(it):
    return norm(" ".join([it.get("title", ""), it.get("summary", ""), it.get("text", "")]))


def _stories_for_prompt(stories):
    return json.dumps([{"story_id": s["id"], "items": [
        {"item_id": it["id"], "source": it["source"], "title": it["title"],
         "text": (it.get("summary", "") + " " + it.get("text", ""))[:3000]}
        for it in s["items"]]} for s in stories], ensure_ascii=False)


def _valid_fields(raw):
    fields, seen = [], set()
    if not isinstance(raw, list):
        return fields
    for f in raw:
        if not isinstance(f, dict):
            continue
        key, label = f.get("key"), f.get("label")
        if not isinstance(key, str) or not isinstance(label, str):
            continue
        key, label = key.strip(), label.strip()
        if not key or not label or key in seen:
            continue
        seen.add(key)
        fields.append({"key": key, "label": label})
        if len(fields) == 4:
            break
    return fields


def _valid_claims(raw):
    claims = []
    if not isinstance(raw, list):
        return claims
    for c in raw:
        if not isinstance(c, dict):
            continue
        if all(isinstance(c.get(k), str) and c[k].strip()
               for k in ("item_id", "field", "value", "quote")):
            claim = {k: c[k].strip() for k in ("item_id", "field", "value", "quote")}
            if isinstance(c.get("same"), str) and c["same"].strip():
                claim["same"] = c["same"].strip()
            claims.append(claim)
    return claims


def _call(llm, prompt, exclude=None):
    """קורא ל-LLM ומחזיר (dict, ספק). תומך גם ב-fake שמחזיר dict בלבד."""
    try:
        result = llm(prompt, exclude=exclude)
    except TypeError:
        result = llm(prompt)
    if isinstance(result, tuple) and len(result) == 2:
        return result
    return result, None


def extract(stories, llm, double_check=False, min_sources=2):
    """שולח סיפורים בקבוצות ומחזיר {stories, errors, stats}.

    מבנה תשובה שגוי מדלג על סיפור; כשל ספקים נספר ב-stats כדי שהקורא
    יוכל להכשיל את הריצה אם כל הבקשות נכשלו.
    """
    out, errors = [], []
    stats = {"batches": 0, "batch_failures": 0, "skipped_malformed": 0,
             "skipped_few_sources": 0, "dropped": Counter()}
    for k in range(0, len(stories), BATCH):
        chunk = stories[k:k + BATCH]
        stats["batches"] += 1
        try:
            res, provider = _call(llm, EXTRACT_PROMPT.format(
                stories=_stories_for_prompt(chunk)))
        except Exception as e:
            stats["batch_failures"] += 1
            errors.append(f"extract: {e}")
            continue
        raw_stories = res.get("stories") if isinstance(res, dict) else None
        if not isinstance(raw_stories, list):
            stats["skipped_malformed"] += len(chunk)
            errors.append("extract: תשובת המודל בלי רשימת stories תקינה")
            continue
        by_id = {}
        for r in raw_stories:
            if isinstance(r, dict) and isinstance(r.get("story_id"), str):
                by_id[r["story_id"]] = r
        for s in chunk:
            r = by_id.get(s["id"])
            if r is None:
                stats["skipped_malformed"] += 1
                continue
            exclude_raw = r.get("exclude", [])
            excl = ({x for x in exclude_raw if isinstance(x, str)}
                    if isinstance(exclude_raw, list) else set())
            story = {**s, "items": [it for it in s["items"] if it["id"] not in excl]}
            if len(story["items"]) < min_sources:
                stats["skipped_few_sources"] += 1
                continue
            title = r.get("title")
            if isinstance(title, str) and title.strip():
                story["title"] = title.strip()
            section = r.get("section")
            story["section"] = section if section in SECTIONS else "חדשות"
            story["provider"] = provider
            verified = verify(story, _valid_fields(r.get("fields")),
                              _valid_claims(r.get("claims")),
                              llm=llm, double_check=double_check,
                              provider=provider)
            stats["dropped"].update(d["reason"] for d in verified["dropped"])
            out.append(verified)
    stats["dropped"] = dict(stats["dropped"])
    return {"stories": out, "errors": errors, "stats": stats}


def verify(story, fields, claims, llm=None, double_check=False, provider=None):
    items = story["items"]
    by_id = {it["id"]: it for it in items}
    fields = _valid_fields(fields)
    field_keys = {f["key"] for f in fields}

    candidates, dropped = [], []
    for c in _valid_claims(claims):
        it = by_id.get(c["item_id"])
        q = norm(c["quote"])
        if not it or c["field"] not in field_keys:
            dropped.append({**c, "reason": "unknown_item_or_field"})
        elif len(q) < 4 or q not in item_text(it):
            dropped.append({**c, "reason": "quote_not_found"})
        elif not value_supported(c["value"], c["quote"]):
            dropped.append({**c, "reason": "value_not_supported"})
        else:
            candidates.append(c)

    check_status = "off"
    verified = candidates
    if candidates and double_check and llm is not None:
        try:
            pairs = "\n".join(
                f'{i}. ערך: "{c["value"]}" | ציטוט: "{c["quote"]}"'
                for i, c in enumerate(candidates))
            # exclude מבטיח ספק שונה מהמחלץ; אם אין כזה, NoProviderError.
            res, checker_provider = _call(
                llm, CHECK_PROMPT.format(pairs=pairs), exclude=provider)
            if provider is not None and checker_provider == provider:
                check_status = "skipped_same_provider"
            else:
                results = res.get("results") if isinstance(res, dict) else None
                if isinstance(results, list):
                    ok = {r.get("i"): r.get("ok") == "yes" for r in results
                          if isinstance(r, dict)}
                    verified = [c for i, c in enumerate(candidates) if ok.get(i)]
                    dropped += [{**c, "reason": "not_supported"}
                                for i, c in enumerate(candidates) if not ok.get(i)]
                    check_status = f"done:{checker_provider or 'unknown'}"
                else:
                    check_status = "skipped_malformed"
        except Exception:
            # אין ספק שני או שהוא נכשל: נשארת בדיקת הקוד, והסטטוס מתועד.
            check_status = "skipped_unavailable"

    table = {it["id"]: {} for it in items}
    for c in verified:
        table[c["item_id"]].setdefault(c["field"], c)
    fields = [f for f in fields if any(f["key"] in row for row in table.values())]

    gaps, outliers = {}, {it["id"]: [] for it in items}
    for f in fields:
        entries = [(i, table[i][f["key"]])
                   for i in table if f["key"] in table[i]]
        gaps[f["key"]] = any(
            not claims_agree(a[1], b[1])
            for x, a in enumerate(entries) for b in entries[x + 1:])
        if gaps[f["key"]] and len(entries) > 2:
            # החריגים: מי שלא תואם את רוב האחרים. בשני מקורות אין "רוב".
            for item_id, value in entries:
                agree = sum(1 for other_id, other in entries
                            if other_id != item_id
                            and claims_agree(value, other))
                if agree < (len(entries) - 1) / 2:
                    outliers[item_id].append(f["key"])

    in_headline = {
        i: [k for k, c in row.items() if norm(c["quote"]) in norm(by_id[i]["title"])]
        for i, row in table.items()}

    story.update(fields=fields, table=table, gaps=gaps, outliers=outliers,
                 in_headline=in_headline, gap_count=sum(gaps.values()),
                 dropped=dropped, check_status=check_status,
                 latest=max(it["published"] for it in items))
    return story
