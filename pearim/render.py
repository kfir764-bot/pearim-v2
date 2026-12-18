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

from . import build

IL = ZoneInfo("Asia/Jerusalem")
e = html.escape
DAYS = ["שני", "שלישי", "רביעי", "חמישי", "שישי", "שבת", "ראשון"]

# מיקום משוער על המפה הפוליטית, לתצוגה בלבד. הסדר: ימין ← שמאל.
LEAN = {
    "ערוץ 14": "ימין", "ישראל היום": "ימין", "סרוגים": "ימין",
    "כיפה": "ימין", "ערוץ 7": "ימין",
    "מעריב": "מרכז", "גלובס": "מרכז", "וואלה": "מרכז", "i24NEWS": "מרכז",
    "זמן ישראל": "מרכז־שמאל", "הארץ": "שמאל", "דבר": "שמאל",
    "שיחה מקומית": "שמאל", "העין השביעית": "שמאל", "המקום הכי חם": "שמאל",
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
    """רצועת מקורות: ורוד רק למקור שמסר גרסה שונה מהרוב. בלי המילה "חריג", לפי חוות הדעת המשפטית."""
    outliers = story.get("outliers", {})
    cells = []
    for it in story["items"]:
        cls = "g" if outliers.get(it["id"]) else "a"
        cells.append(f'<span class="{cls}"></span>')
    return '<span class="strip" aria-hidden="true">' + "".join(cells) + "</span>"


def gap_text(n, sources):
    g = "כולם מסכימים" if n == 0 else ("פער אחד" if n == 1 else f"{n} פערים")
    return f"{sources} ערוצים, {g}"


def coverage(s):
    """סרגל סיקור בסגנון Ground News: כמה ערוצים מכל צד סיקרו."""
    counts = {"ימין": 0, "מרכז": 0, "מרכז־שמאל": 0, "שמאל": 0}
    for it in s["items"]:
        lean = LEAN.get(it["source"])
        if lean in counts:
            counts[lean] += 1
    total = sum(counts.values()) or 1
    segs = ""
    for lean, cls in (("ימין", "cov-r"), ("מרכז", "cov-c"),
                      ("מרכז־שמאל", "cov-cl"), ("שמאל", "cov-l")):
        if counts[lean]:
            pct = round(100 * counts[lean] / total)
            segs += (f'<span class="cov-seg {cls}" style="width:{pct}%" '
                     f'title="{lean}: {counts[lean]}"></span>')
    labels = " · ".join(f"{lean} {n}" for lean, n in counts.items() if n)
    return (f'<span class="cov" role="img" aria-label="סיקור לפי צד: {e(labels)}">'
            f'{segs}</span><span class="cov-labels">{e(labels)}</span>')


def _field_values(s, field):
    """[(ערך להצגה, [(כתבה, ציטוט), ...]), ...] מקובץ לפי אותה עובדה.

    ערוצים שדיווחו אותה עובדה בניסוח שונה מקובצים יחד, אבל הערך המוצג
    מורכב רק מהמילים שהערוצים עצמם כתבו ("נהרגו שלושה / 3 הרוגים"),
    כדי שלא נייחס לאף ערוץ ניסוח שלא שלו.
    """
    groups = []
    for it in sorted(s["items"], key=lambda x: x["published"]):
        c = s["table"].get(it["id"], {}).get(field["key"])
        if not c:
            continue
        for g in groups:
            if all(build.claims_agree(c, other) for _it, other in g):
                g.append((it, c))
                break
        else:
            groups.append([(it, c)])
    out = []
    for g in groups:
        shown = []
        for _it, c in g:
            if c["value"] not in shown:
                shown.append(c["value"])
        out.append((" / ".join(shown), g))
    return sorted(out, key=lambda kv: -len(kv[1]))


def summary_box(s):
    """פסקת 'בקצרה': מה מאומת ומוסכם, ומהם הפערים. נבנית רק
    מהערכים המאומתים בטבלה, בלי המצאות של מודל."""
    agreed, gaps = [], []
    for f in s["fields"]:
        vals = _field_values(s, f)
        if not vals:
            continue
        if s["gaps"].get(f["key"]):
            parts = []
            for _shown, members in vals:
                # כל ערוץ עם המילים שלו בלבד, גם בתוך קבוצה מאוחדת.
                by_value = {}
                for it, c in members:
                    by_value.setdefault(c["value"], []).append(it["source"])
                for value, sources in by_value.items():
                    verb = "דיווח" if len(sources) == 1 else "דיווחו"
                    parts.append(f"{', '.join(sources)} {verb} «{value}»")
            gaps.append(f"<b>{e(f['label'])}:</b> " + "; ".join(e(p) for p in parts))
        else:
            agreed.append(f"<b>{e(f['label'])}:</b> {e(vals[0][0])}")
    covered = {it["source"] for it in s["items"]}
    missing_sides = [lean for lean in ("ימין", "מרכז", "שמאל")
                     if not any(LEAN.get(src) == lean or
                                (lean == "שמאל" and LEAN.get(src) == "מרכז־שמאל")
                                for src in covered)]
    blind = ""
    if missing_sides:
        blind = (f'<p class="blind">👁 נקודת עיוורון: אף ערוץ מה'
                 f'{e(" וה".join(missing_sides))} לא סיקר את הסיפור הזה אצלנו.</p>')
    agreed_html = ("<p>✅ <b>מה מאומת ומוסכם:</b> " + " · ".join(agreed) + "</p>"
                   if agreed else
                   "<p>✅ <b>מה מאומת:</b> אין פרט שכל הערוצים הסכימו עליו.</p>")
    gaps_html = ("<p>⚡ <b>איפה הפערים:</b></p><ul>"
                 + "".join(f"<li>{g}</li>" for g in gaps) + "</ul>"
                 if gaps else
                 "<p>⚡ <b>איפה הפערים:</b> אין. כל הערוצים דיווחו את אותם פרטים.</p>")
    return f'<section class="brief"><h2>בקצרה</h2>{agreed_html}{gaps_html}{blind}</section>'


def field_cards(s):
    """כרטיס לכל שדה: הערכים, ומתחת לכל ערך הערוצים שדיווחו אותו."""
    out = []
    for f in s["fields"]:
        vals = _field_values(s, f)
        is_gap = bool(s["gaps"].get(f["key"]))
        badge = ('<span class="gap-badge">פער</span>' if is_gap
                 else '<span class="agree-badge">הסכמה</span>')
        blocks = ""
        for value, members in vals:
            chips = "".join(source_chip(it["source"]) for it, _c in members)
            quotes = "".join(
                f'<details><summary>{e(it["source"])} · {when(it["published"])}</summary>'
                f'<blockquote class="quote">״{e(c["quote"])}״</blockquote>'
                f'<a href="{e(_safe_url(it["url"]))}" rel="nofollow noopener" '
                f'target="_blank">לכתבה ב{e(it["source"])} ←</a></details>'
                for it, c in members)
            blocks += (f'<div class="val-block"><div class="val">{e(value)}</div>'
                       f'<div class="chips">{chips}</div>{quotes}</div>')
        missing = [it for it in s["items"]
                   if not s["table"].get(it["id"], {}).get(f["key"])]
        if missing:
            blocks += ('<p class="missing">לא צוין ב: '
                       + ", ".join(e(it["source"]) for it in missing) + "</p>")
        out.append(f'<section class="field-card{" is-gap" if is_gap else ""}">'
                   f'<h3>{e(f["label"])} {badge}</h3>{blocks}</section>')
    return "".join(out)


def headlines(s):
    rows = ""
    for it in sorted(s["items"], key=lambda x: x["published"]):
        rows += (f'<li>{source_chip(it["source"])} '
                 f'<a href="{e(_safe_url(it["url"]))}" rel="nofollow noopener" '
                 f'target="_blank">{e(it["title"])}</a> '
                 f'<span class="m">{when(it["published"])}</span></li>')
    return f'<section class="headlines"><h2>הכותרות כמו שנכתבו</h2><ul>{rows}</ul></section>'


def story_page(s):
    chips = "".join(source_chip(it["source"]) for it in s["items"])
    body = f"""<article>
<p class="meta"><b>{e(s['section'])}</b> {gap_text(s['gap_count'], len(s['items']))} · עודכן {when(s.get('latest', 0))}</p>
<h1>{e(s['title'])}</h1>
<div class="story-chips">{chips}</div>
<div class="cov-wrap">{coverage(s)}</div>
{summary_box(s)}
<h2 class="sec-h">מי אמר מה, פרט־פרט</h2>
{field_cards(s)}
{headlines(s)}
<p class="legend">כל ערך מוצג רק אם הציטוט שמתחתיו מופיע מילה־במילה בכתבה
וגם תומך בערך. לחצו על שם ערוץ כדי לראות את הציטוט וקישור לכתבה.</p>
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
        return (f'<a class="{cls}" href="s/{s["id"]}.html" '
                f'data-section="{e(s["section"])}" data-gaps="{s["gap_count"]}" '
                f'data-title="{e(s["title"])}">'
                f'<span class="sec">{e(s["section"])} · {when(s.get("latest", 0))}</span>'
                f'<span class="t">{e(s["title"])}</span>{strip(s)}'
                f'<span class="cov-wrap">{coverage(s)}</span>'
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
    sections = sorted({s["section"] for s in stories})
    filters = ('<div class="filters" role="group" aria-label="סינון סיפורים">'
               '<button class="fbtn on" data-f="all">הכול</button>'
               '<button class="fbtn" data-f="gaps">רק עם פערים ⚡</button>'
               '<button class="fbtn" data-f="agree">כולם מסכימים ✅</button>'
               + "".join(f'<button class="fbtn" data-f="sec:{e(sec)}">{e(sec)}</button>'
                         for sec in sections)
               + '<input id="q" type="search" placeholder="חיפוש סיפור…" '
                 'aria-label="חיפוש סיפור"></div>')
    script = """<script>
const btns=document.querySelectorAll('.fbtn'),q=document.getElementById('q');
let mode='all';
function apply(){const term=(q.value||'').trim();
 document.querySelectorAll('.grid .card').forEach(c=>{
  let show=true;
  if(mode==='gaps')show=+c.dataset.gaps>0;
  else if(mode==='agree')show=+c.dataset.gaps===0;
  else if(mode.startsWith('sec:'))show=c.dataset.section===mode.slice(4);
  if(term&&!c.dataset.title.includes(term))show=false;
  c.style.display=show?'':'none';});}
btns.forEach(b=>b.onclick=()=>{btns.forEach(x=>x.classList.remove('on'));
 b.classList.add('on');mode=b.dataset.f;apply();});
q.oninput=apply;
</script>"""
    body = f"""{stats}
<section class="lead-wrap"><h2 class="kicker">⚡ הסיפור עם הכי הרבה פערים</h2>{card(lead, "card lead")}</section>
{filters}
<div class="cols"><section><h2>עוד סיפורים</h2><div class="grid">{cards}</div></section>
<aside><h2>הכי שנויים במחלוקת</h2><ol>{top or '<li>כרגע כל הערוצים מסכימים.</li>'}</ol>
<div class="how"><h3>איך קוראים את זה?</h3>
<p>כל כרטיס הוא אירוע אחד שדווח בכמה ערוצים. הרצועה מראה את הערוצים:
<span class="sw a"></span> דיווח כמו רוב הערוצים, <span class="sw g"></span> גרסה שונה.
בתוך הסיפור: טבלה עם הערך שכל ערוץ דיווח, והציטוט שעליו הוא מבוסס.</p>
<p>התגיות צבועות לפי מיקום משוער: <span class="chip lean-r">ימין</span>
<span class="chip lean-c">מרכז</span> <span class="chip lean-l">שמאל</span></p>
<p>הסרגל הצבעוני בכל כרטיס מראה כמה ערוצים מכל צד סיקרו את הסיפור —
ואם צד שלם חסר, זו נקודת העיוורון שלו.</p></div>
</aside></div>{script}"""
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
<li><b>מרכז:</b> מעריב, גלובס, וואלה, i24NEWS</li>
<li><b>מרכז־שמאל ושמאל:</b> זמן ישראל, הארץ, דבר, שיחה מקומית, העין השביעית, המקום הכי חם בגיהנום</li>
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
