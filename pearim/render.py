"""בניית האתר: קבצי HTML סטטיים בעברית RTL, עם שעון ישראל אמיתי.

שיפורים: ZoneInfo (שעון קיץ), ציטוטים גלויים ונגישים בדף, meta
description, ניקוי דפי סיפורים ישנים, מיון לפי פערים ואז עדכניות,
ודף "אודות" שמסביר את השיטה.
"""
import html
import os
import shutil
from datetime import datetime
from zoneinfo import ZoneInfo

IL = ZoneInfo("Asia/Jerusalem")
e = html.escape
DAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]

# מיקום משוער על המפה הפוליטית, לתצוגה בלבד. הסדר: ימין ← שמאל.
LEAN = {
    "ערוץ 14": "ימין", "ישראל היום": "ימין", "סרוגים": "ימין",
    "כיפה": "ימין", "ערוץ 7": "ימין",
    "מעריב": "מרכז", "גלובס": "מרכז", "וואלה": "מרכז",
    "זמן ישראל": "מרכז־שמאל", "הארץ": "שמאל", "דבר": "שמאל",
    "שיחה מקומית": "שמאל",
}
LEAN_CLASS = {"ימין": "lean-r", "מרכז": "lean-c",
              "מרכז־שמאל": "lean-cl", "שמאל": "lean-l"}


def source_chip(source):
    lean = LEAN.get(source, "")
    cls = LEAN_CLASS.get(lean, "lean-c")
    title = f' title="{e(lean)}"' if lean else ""
    return f'<span class="chip {cls}"{title}>{e(source)}</span>'


def spectrum():
    cells = "".join(source_chip(s) for s in LEAN)
    return f'<div class="spectrum" aria-label="הערוצים באתר, מימין לשמאל">{cells}</div>'


def _dt(ts):
    return datetime.fromtimestamp(ts, IL)


def hhmm(ts):
    return _dt(ts).strftime("%H:%M")


def when(ts, now=None):
    """שעה, עם תאריך כשהכתבה לא מהיום (חלון 24 שעות חוצה חצות)."""
    d = _dt(ts)
    today = (now or datetime.now(IL)).date()
    if d.date() == today:
        return d.strftime("%H:%M")
    return d.strftime("%d.%m %H:%M")


def _safe_url(url):
    return url if isinstance(url, str) and url.startswith(("http://", "https://")) else "#"


def page(title, body, rel="", description="פערים: מי אמר מה, ואיפה זה לא מסתדר. השוואת דיווחים בין ערוצי החדשות, עם ציטוט לכל ערך."):
    today = datetime.now(IL)
    return f"""<!doctype html>
<html lang="he" dir="rtl"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{e(title)}</title>
<meta name="description" content="{e(description)}">
<meta property="og:title" content="{e(title)}">
<meta property="og:description" content="{e(description)}">
<meta property="og:type" content="website">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Frank+Ruhl+Libre:wght@500;700;900&family=Assistant:wght@400;600;700;800&display=swap" rel="stylesheet">
<link rel="stylesheet" href="{rel}style.css">
</head><body>
<div class="topbar"><div class="wrap"><span>יום {DAYS[today.weekday()]}, {today.strftime('%d.%m.%Y')}</span><span>עודכן לאחרונה ב-{today.strftime('%H:%M')}</span></div></div>
<header><div class="wrap masthead">
<nav class="mast-nav"><a href="{rel}about.html">אודות והשיטה</a></nav>
<a class="logo" href="{rel}index.html">פערים<span class="bars" aria-hidden="true"><i></i><i></i></span></a>
<span class="tag">מי אמר מה. ואיפה זה לא מסתדר.</span>
{spectrum()}
</div></header>
<main class="wrap">{body}</main>
<footer><div class="wrap">פערים לא קובע מי צודק. אנחנו מראים מי דיווח מה ומתי, עם ציטוט וקישור לכל כתבה. פערים אינו קשור לכלי התקשורת המוזכרים ואינו ממומן על ידם. מצאתם טעות? <a href="mailto:fix@pearim.co.il">דווחו לנו</a> והתא יוסר לבדיקה.</div></footer>
</body></html>"""


def strip(story):
    """רצועת מקורות: ורוד רק למקור שחריג מהרוב, לא לכולם."""
    outliers = story.get("outliers", {})
    cells = []
    for it in story["items"]:
        cls = "g" if outliers.get(it["id"]) else "a"
        cells.append(f'<span class="{cls}"></span>')
    return '<span class="strip" aria-hidden="true">' + "".join(cells) + "</span>"


def gap_text(n, sources):
    g = "כולם מסכימים" if n == 0 else ("פער אחד" if n == 1 else f"{n} פערים")
    return f"{sources} ערוצים, {g}"


def story_page(s):
    fields = s["fields"]
    head = "".join(f"<th scope=\"col\">{e(f['label'])}</th>" for f in fields)
    rows = ""
    for it in sorted(s["items"], key=lambda x: x["published"]):
        row = s["table"][it["id"]]
        tds = ""
        for f in fields:
            c = row.get(f["key"])
            if not c:
                tds += '<td class="none">לא צוין</td>'
                continue
            val = e(c["value"])
            if s["gaps"].get(f["key"]):
                val = f'<span class="hl b">{val}</span>'
            if f["key"] in s["in_headline"].get(it["id"], ()):
                val += ' <span class="inh">בכותרת</span>'
            # הציטוט גלוי בדף ונגיש, לא רק ב-title שדורש ריחוף עכבר.
            tds += (f'<td>{val}<blockquote class="quote">״{e(c["quote"])}״'
                    f'</blockquote></td>')
        rows += (f'<tr><th scope="row" class="src">{source_chip(it["source"])}</th>'
                 f'<td class="head"><a href="{e(_safe_url(it["url"]))}" rel="nofollow noopener" target="_blank">{e(it["title"])}</a></td>'
                 f"<td>{when(it['published'])}</td>{tds}</tr>")
    chips = "".join(source_chip(it["source"]) for it in s["items"])
    body = f"""<article>
<p class="meta"><b>{e(s['section'])}</b> {gap_text(s['gap_count'], len(s['items']))} · עודכן {when(s.get('latest', 0))}</p>
<h1>{e(s['title'])}</h1>
<div class="story-chips">{chips}</div>
<div class="tablewrap"><table>
<caption>השוואת הדיווחים על הסיפור בין הערוצים</caption>
<thead><tr><th scope="col" rowspan="2">ערוץ</th><th scope="col" rowspan="2" class="head">הכותרת שנכתבה</th><th scope="col" rowspan="2">שעה</th><th scope="colgroup" colspan="{max(len(fields), 1)}" class="grp">הנתונים שהוצגו</th></tr>
<tr class="sub">{head}</tr></thead><tbody>{rows}</tbody></table></div>
<p class="legend"><span class="hl">סימון ורוד</span> הערך שונה בין הערוצים. מתחת לכל ערך מופיע הציטוט מהכתבה שעליו הוא מבוסס.</p>
</article>"""
    desc = f"{s['title']} — {gap_text(s['gap_count'], len(s['items']))}. השוואת דיווחים עם ציטוט לכל ערך."
    return page(s["title"] + " | פערים", body, rel="../", description=desc)


def index_page(stories):
    stories = sorted(stories, key=lambda s: (-s["gap_count"], -s.get("latest", 0),
                                             -len(s["items"])))
    if not stories:
        return page("פערים", '<p class="empty">עוד אין סיפורים שדווחו בשני ערוצים לפחות. הדף מתעדכן אוטומטית.</p>')
    def card(s, cls="card"):
        chips = "".join(source_chip(it["source"]) for it in s["items"])
        gap = (f'<span class="gap-badge">{s["gap_count"]} פערים</span>'
               if s["gap_count"] else '<span class="agree-badge">כולם מסכימים</span>')
        return (f'<a class="{cls}" href="s/{s["id"]}.html">'
                f'<span class="sec">{e(s["section"])} · {when(s.get("latest", 0))}</span>'
                f'<span class="t">{e(s["title"])}</span>{strip(s)}'
                f'<span class="chips">{chips}</span>'
                f'<span class="m">{gap} · {len(s["items"])} ערוצים</span></a>')

    lead, rest = stories[0], stories[1:]
    cards = "".join(card(s) for s in rest)
    top = "".join(
        f'<li><a href="s/{s["id"]}.html">{e(s["title"])}</a><span>{gap_text(s["gap_count"], len(s["items"]))}</span></li>'
        for s in stories[:5] if s["gap_count"])
    total_gaps = sum(s["gap_count"] for s in stories)
    sources = {it["source"] for s in stories for it in s["items"]}
    stats = (f'<div class="stats"><span><b>{len(stories)}</b> סיפורים</span>'
             f'<span><b>{total_gaps}</b> פערים בין דיווחים</span>'
             f'<span><b>{len(sources)}</b> ערוצים משני הצדדים</span></div>')
    body = f"""{stats}
<section class="lead-wrap"><h2 class="kicker">הסיפור עם הכי הרבה פערים</h2>{card(lead, "card lead")}</section>
<div class="cols"><section><h2>עוד סיפורים</h2><div class="grid">{cards}</div></section>
<aside><h2>הכי שנויים במחלוקת</h2><ol>{top or '<li>כרגע כל הערוצים מסכימים.</li>'}</ol>
<div class="how"><h3>איך קוראים את זה?</h3>
<p>כל כרטיס הוא אירוע אחד שדווח בכמה ערוצים. הרצועה מראה את הערוצים:
<span class="sw a"></span> מסכים עם הרוב, <span class="sw g"></span> חריג.
בתוך הסיפור: טבלה עם הערך שכל ערוץ דיווח, והציטוט שעליו הוא מבוסס.</p>
<p>התגיות צבועות לפי מיקום משוער: <span class="chip lean-r">ימין</span>
<span class="chip lean-c">מרכז</span> <span class="chip lean-l">שמאל</span></p></div>
</aside></div>"""
    return page("פערים | מי אמר מה", body)


def about_page():
    body = """<article class="about">
<h1>אודות והשיטה</h1>
<p>פערים אוסף כתבות מערוצי חדשות ישראליים, מקבץ כתבות על אותו אירוע,
ומשווה את העובדות המרכזיות שכל ערוץ דיווח: מספרים, מקום, סיבה ומה צפוי הלאה.</p>
<h2>איך זה עובד</h2>
<ol>
<li>איסוף כותרות ותקצירים מפידי RSS של הערוצים.</li>
<li>קיבוץ כתבות לאותו סיפור בקוד, לפי מילים משותפות וקרבה בזמן.</li>
<li>מודל שפה מחלץ עובדות להשוואה, עם ציטוט מדויק לכל ערך.</li>
<li>בדיקת קוד: טענה מוצגת רק אם הציטוט מופיע מילה־במילה בכתבה וגם הערך נתמך בציטוט.</li>
</ol>
<p>פערים לא קובע מי צודק. כשערוצים מדווחים אחרת, אנחנו מראים את הגרסאות
זו לצד זו, עם הציטוט, השעה וקישור לכתבה המקורית.</p>
<h2>הערוצים</h2>
<p>האתר עוקב אחרי ערוצים משני צדי המפה הפוליטית, כדי שההשוואה תהיה
בין גרסאות שבאמת שונות זו מזו:</p>
<ul>
<li><b>ימין:</b> ערוץ 14, ישראל היום, סרוגים, כיפה, ערוץ 7</li>
<li><b>מרכז:</b> מעריב, גלובס, וואלה</li>
<li><b>מרכז־שמאל ושמאל:</b> זמן ישראל, הארץ, דבר, שיחה מקומית</li>
</ul>
<p>המיקום על המפה הוא הערכה גסה לצורך תצוגה בלבד, ולא קביעה על כל כתבה.</p>
</article>"""
    return page("אודות והשיטה | פערים", body,
                description="איך פערים משווה דיווחים בין ערוצי החדשות, ואיך כל ערך מאומת מול ציטוט מהכתבה.")


def write_site(stories, out_dir, static_dir):
    stories_dir = os.path.join(out_dir, "s")
    os.makedirs(stories_dir, exist_ok=True)
    shutil.copy(os.path.join(static_dir, "style.css"),
                os.path.join(out_dir, "style.css"))
    live = set()
    for s in stories:
        name = s["id"] + ".html"
        live.add(name)
        with open(os.path.join(stories_dir, name), "w", encoding="utf-8") as f:
            f.write(story_page(s))
    # ניקוי דפי סיפורים שכבר לא באתר.
    for name in os.listdir(stories_dir):
        if name.endswith(".html") and name not in live:
            os.remove(os.path.join(stories_dir, name))
    with open(os.path.join(out_dir, "index.html"), "w", encoding="utf-8") as f:
        f.write(index_page(stories))
    with open(os.path.join(out_dir, "about.html"), "w", encoding="utf-8") as f:
        f.write(about_page())
