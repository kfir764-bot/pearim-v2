"""איסוף כתבות מפידי RSS ו-Atom. ספריית תקן בלבד.

עקרונות:
- פיד אחד שנופל לא עוצר את השאר, אבל הסטטיסטיקה מדווחת כמה פידים הצליחו,
  כדי שהקורא יוכל להכשיל את הריצה כשכולם נופלים.
- מזהה הכתבה נגזר מה-URL אחרי הסרת פרמטרי מעקב, כדי שאותה כתבה עם
  utm שונה לא תיספר פעמיים.
- תאריך עתידי (שעון שרת שגוי בפיד) נחתך ל"עכשיו".
"""
import gzip
import hashlib
import html
import json
import re
import time
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime

UA = "Mozilla/5.0 (compatible; PearimBot/0.2; +https://pearim.co.il/about)"
TAG_RE = re.compile(r"<[^>]+>")
MAX_FEED_BYTES = 2_000_000
MAX_PAGE_BYTES = 1_000_000
TRACKING_PARAMS = {
    "fbclid", "gclid", "dclid", "msclkid", "mc_cid", "mc_eid",
    "igshid", "ref", "ref_src", "spm", "_ga",
}


def clean(text):
    """הסרת תגיות HTML, פענוח ישויות וצמצום רווחים."""
    text = html.unescape(TAG_RE.sub(" ", text or ""))
    return re.sub(r"\s+", " ", text).strip()


def canonical_url(url):
    """URL נקי מפרמטרי מעקב ומ-fragment, לצורך מזהה יציב."""
    try:
        parts = urllib.parse.urlsplit((url or "").strip())
    except ValueError:
        return (url or "").strip()
    query = [
        (k, v) for k, v in urllib.parse.parse_qsl(parts.query, keep_blank_values=True)
        if not k.lower().startswith("utm_") and k.lower() not in TRACKING_PARAMS
    ]
    return urllib.parse.urlunsplit((
        parts.scheme.lower(), parts.netloc.lower(), parts.path,
        urllib.parse.urlencode(query), "",
    ))


def item_id(url):
    return hashlib.sha1(canonical_url(url).encode("utf-8")).hexdigest()[:16]


def _get(url, timeout=20, max_bytes=MAX_FEED_BYTES):
    req = urllib.request.Request(
        url, headers={"User-Agent": UA, "Accept-Encoding": "gzip"})
    with urllib.request.urlopen(req, timeout=timeout) as r:
        data = r.read(max_bytes + 1)
    if len(data) > max_bytes:
        raise ValueError(f"תגובה גדולה מדי מ-{url} (מעל {max_bytes} בתים)")
    if data[:2] == b"\x1f\x8b":  # חלק מהפידים (למשל וואלה) חוזרים דחוסים
        data = gzip.decompress(data)
        if len(data) > max_bytes:
            raise ValueError(f"תגובה גדולה מדי מ-{url} (מעל {max_bytes} בתים)")
    return data


def _local(tag):
    """שם תגית בלי namespace: '{http://www.w3.org/2005/Atom}entry' -> 'entry'."""
    return tag.rsplit("}", 1)[-1]


def _child_text(elem, names):
    for child in elem:
        if _local(child.tag) in names:
            text = "".join(child.itertext()).strip()
            if text:
                return text
    return ""


def _atom_link(elem):
    fallback = ""
    for child in elem:
        if _local(child.tag) != "link":
            continue
        href = (child.get("href") or "").strip()
        if not href:
            continue
        if child.get("rel") in (None, "alternate"):
            return href
        fallback = fallback or href
    return fallback


def _parse_date(raw, now):
    if not raw:
        return now
    raw = raw.strip()
    ts = None
    try:  # RFC 822 (RSS)
        dt = parsedate_to_datetime(raw)
        if dt is not None:
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ts = dt.timestamp()
    except (TypeError, ValueError):
        pass
    if ts is None:
        try:  # ISO 8601 (Atom)
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
            if dt.tzinfo is None:
                dt = dt.replace(tzinfo=timezone.utc)
            ts = dt.timestamp()
        except ValueError:
            return now
    return min(ts, now)  # חיתוך תאריכים עתידיים


def parse_feed(xml_bytes, source, now=None):
    """פענוח RSS 2.0 או Atom לרשימת כתבות אחידה."""
    now = time.time() if now is None else now
    root = ET.fromstring(xml_bytes)
    items = []
    for elem in root.iter():
        kind = _local(elem.tag)
        if kind not in ("item", "entry"):
            continue
        title = clean(_child_text(elem, {"title"}))
        # פיד Google News מוסיף " - שם המקור" בסוף הכותרת.
        if " - " in title and _child_text(elem, {"link"}).startswith(
                "https://news.google.com/"):
            title = title.rsplit(" - ", 1)[0].strip()
        if kind == "item":
            link = _child_text(elem, {"link", "guid"})
            summary = clean(_child_text(elem, {"description", "summary", "encoded"}))
            pub = _child_text(elem, {"pubDate", "date", "published", "updated"})
        else:
            link = _atom_link(elem)
            summary = clean(_child_text(elem, {"summary", "content"}))
            pub = _child_text(elem, {"published", "updated"})
        link = link.strip()
        if not title or not link:
            continue
        items.append({
            "id": item_id(link),
            "source": source,
            "title": title,
            "summary": summary,
            "url": canonical_url(link),
            "published": _parse_date(pub, now),
            "text": "",
        })
    return items


def fetch_all(feeds_path, fetch_full_text=False, retries=1, now=None):
    """מחזיר (items, errors, stats). ניסיון חוזר אחד לכל פיד שנכשל."""
    with open(feeds_path, encoding="utf-8") as f:
        feeds = json.load(f)["feeds"]
    items, errors = [], []
    ok = 0
    for feed in feeds:
        last_err = None
        for _attempt in range(retries + 1):
            try:
                items += parse_feed(_get(feed["url"]), feed["source"], now=now)
                last_err = None
                break
            except Exception as e:  # פיד אחד שנופל לא עוצר את השאר
                last_err = e
        if last_err is None:
            ok += 1
        else:
            errors.append(f"{feed['source']}: {last_err}")
    if fetch_full_text:
        # כבוי כברירת מחדל: קריאת הכתבה המלאה תלויה בתשובה משפטית.
        for it in items:
            try:
                raw = _get(it["url"], max_bytes=MAX_PAGE_BYTES)
                it["text"] = clean(raw.decode("utf-8", "ignore"))[:20000]
            except Exception:
                pass
    stats = {"feeds_total": len(feeds), "feeds_ok": ok, "feeds_failed": len(feeds) - ok}
    return items, errors, stats
