"""פערים: ריצה אחת של כל התהליך. GitHub Actions מריץ את זה פעם בשעה.

שימוש:
  python main.py           ריצה אמיתית (צריך לפחות ספק LLM אחד עם מפתח)
  python main.py --demo    ריצת ניסיון על נתוני דוגמה, בלי אינטרנט ובלי מפתח

קודי יציאה:
  0  הצלחה
  2  כשל קריטי באיסוף (אין כתבות / כל הפידים נכשלו) — האתר לא נדרס
  3  כל ספקי ה-LLM נכשלו כשיש סיפורים לעבד — לא מפרסמים אתר ריק בשקט
"""
import json
import os
import sys
import time
from collections import Counter

from pearim import build, cluster, fetch, render

HERE = os.path.dirname(os.path.abspath(__file__))


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return default


def save(path, obj):
    """כתיבה אטומית: קובץ זמני ואז החלפה, כדי לא להשאיר JSON חצי כתוב."""
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)


def merge_items(known_items, new_items, now, window):
    """מיזוג כתבות: אותה כתבה (אותו id) מתעדכנת לגרסה האחרונה שנאספה.

    מחזיר רק כתבות בתוך חלון הזמן, עם חיתוך תאריכים עתידיים.
    """
    known = {}
    for it in known_items if isinstance(known_items, list) else []:
        if isinstance(it, dict) and it.get("id") and it.get("source"):
            known[it["id"]] = it
    for it in new_items:
        known[it["id"]] = it  # עדכון ותיקון של הערוץ נכנסים, לא נבלעים
    items = []
    for it in known.values():
        try:
            published = min(float(it["published"]), now)
        except (KeyError, TypeError, ValueError):
            continue
        if published > now - window:
            items.append({**it, "published": published})
    items.sort(key=lambda x: x["published"])
    return items


def _funnel(lines):
    print("— משפך הריצה —")
    for line in lines:
        print(" ", line)


def main(demo=False, base_dir=HERE, data_dir=None, site_dir=None):
    data_dir = data_dir or os.path.join(base_dir, "data")
    site_dir = site_dir or os.path.join(base_dir, "site")
    static_dir = os.path.join(base_dir, "static")
    min_sources = int(os.environ.get("PEARIM_MIN_SOURCES", "2"))
    window = int(os.environ.get("PEARIM_WINDOW_HOURS", "24")) * 3600
    now = time.time()
    errors = []

    if demo:
        from pearim import demo as d
        items, llm, cache = list(d.ITEMS), d.fake_llm, {}
        feed_stats = {"feeds_total": 0, "feeds_ok": 0, "feeds_failed": 0}
    else:
        from pearim.llm import ask_json
        llm = ask_json
        new, fetch_errors, feed_stats = fetch.fetch_all(
            os.path.join(base_dir, "feeds.json"),
            fetch_full_text=os.environ.get("FETCH_FULL_TEXT") == "1")
        errors += fetch_errors
        if feed_stats["feeds_ok"] == 0:
            _funnel([f"פידים: 0/{feed_stats['feeds_total']} הצליחו"])
            for err in errors:
                print("שגיאה:", err)
            print("כשל קריטי: כל הפידים נכשלו, האתר הקיים לא נדרס.")
            return 2
        known = load(os.path.join(data_dir, "items.json"), [])
        items = merge_items(known, new, now, window)
        if not items:
            _funnel(["כתבות בחלון הזמן: 0"])
            print("כשל קריטי: אין כתבות, האתר הקיים לא נדרס.")
            return 2
        save(os.path.join(data_dir, "items.json"), items)
        cache = load(os.path.join(data_dir, "stories.json"), {})
        if not isinstance(cache, dict):
            cache = {}

    by_source = Counter(it["source"] for it in items)
    groups = cluster.group(items, min_sources=min_sources)
    todo = [s for s in groups if s["id"] not in cache]
    # תקרה לריצה אחת: עם הרבה ערוצים מספר הסיפורים גדל, והמכסה
    # החינמית של ספקי ה-LLM מוגבלת. קודם הסיפורים עם הכי הרבה ערוצים.
    max_stories = int(os.environ.get("PEARIM_MAX_STORIES", "9"))
    todo.sort(key=lambda s: (-len(s["items"]), -s["latest"]))
    capped = todo[max_stories:]
    todo = todo[:max_stories]
    double_check = demo or os.environ.get("PEARIM_DOUBLE_CHECK") == "1"
    result = (build.extract(todo, llm, double_check=double_check,
                            min_sources=min_sources)
              if todo else {"stories": [], "errors": [], "stats": {}})
    fresh, stats = result["stories"], result["stats"]
    errors += result["errors"]

    # סיפורים מהמטמון שעדיין חיים; אם חילוץ מחדש נכשל לסיפור שהשתנה,
    # נשמרת הגרסה הקודמת שלו (אותן כתבות) במקום שהוא ייעלם מהאתר.
    live_ids = {s["id"] for s in groups}
    stories = {sid: s for sid, s in cache.items() if sid in live_ids}
    fresh_ids = {s["id"] for s in fresh}
    for s in todo:
        if s["id"] in fresh_ids:
            continue
        item_ids = {it["id"] for it in s["items"]}
        for sid, cached in cache.items():
            if sid not in stories and isinstance(cached, dict) and \
                    {it.get("id") for it in cached.get("items", [])} == item_ids:
                stories[sid] = cached
    stories.update({s["id"]: s for s in fresh})

    dropped = stats.get("dropped", {})
    _funnel([
        "כתבות לפי מקור: " + ", ".join(f"{k} {v}" for k, v in sorted(by_source.items())),
        f"סיפורים מקובצים ({min_sources}+ מקורות): {len(groups)}",
        f"מהמטמון: {len(groups) - len(todo) - len(capped)}, "
        f"נשלחו לחילוץ: {len(todo)}, נחתכו במכסה: {len(capped)}",
        "לחילוץ: " + " | ".join(
            f"{len(s['items'])} ערוצים: {s['title'][:50]}" for s in todo),
        *([f"הגדול שנחתך במכסה: {len(capped[0]['items'])} ערוצים: "
           f"{capped[0]['title'][:50]}"] if capped else []),
        f"חולצו ואומתו: {len(fresh)}, באתר: {len(stories)}",
        "טענות שנפסלו: " + (", ".join(f"{k} {v}" for k, v in sorted(dropped.items()))
                             if dropped else "0"),
        f"דולגו: מבנה שגוי {stats.get('skipped_malformed', 0)}, "
        f"מעט מקורות {stats.get('skipped_few_sources', 0)}",
    ])
    for err in errors:
        print("שגיאה:", err)

    all_providers_failed = (
        todo and stats.get("batches", 0) > 0
        and stats.get("batch_failures", 0) == stats.get("batches", 0))
    if all_providers_failed and not stories:
        print("כשל קריטי: כל ספקי ה-LLM נכשלו ואין סיפורים במטמון. "
              "האתר הקיים לא נדרס.")
        return 3

    if not demo:
        save(os.path.join(data_dir, "stories.json"), stories)
        from pearim.llm import LAST_USED
        if LAST_USED:
            print("ענו:", ", ".join(LAST_USED))
    render.write_site(list(stories.values()), site_dir, static_dir)
    print(f"האתר נבנה ב-{site_dir} עם {len(stories)} סיפורים.")
    if all_providers_failed:
        print("אזהרה: כל ספקי ה-LLM נכשלו; פורסמה גרסת המטמון בלבד.")
        return 3
    return 0


if __name__ == "__main__":
    sys.exit(main(demo="--demo" in sys.argv))
