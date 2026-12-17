"""קריאות ל-LLM עם מעבר אוטומטי בין ספקים.

הסדר נקבע ב-PEARIM_PROVIDERS (ברירת מחדל: gemini,groq,openrouter,claude).
ספק בלי מפתח או בלי שם מודל מדולג. ספק שנכשל (מכסה, תקלה, JSON פגום)
מעביר את הבקשה לספק הבא.

ask_json מחזיר (תוצאה, שם_הספק) כדי שבדיקה שנייה תוכל לדרוש ספק אחר
באמת, דרך הפרמטר exclude.
"""
import json
import os
import urllib.error
import urllib.request

LAST_USED = []  # לדוח: איזה ספק ענה בכל בקשה


class NoProviderError(RuntimeError):
    """אין אף ספק זמין (או שאין ספק שונה מהמוחרג)."""


def _post(url, body, headers, timeout=120):
    req = urllib.request.Request(
        url, data=json.dumps(body).encode("utf-8"),
        headers={"content-type": "application/json", **headers})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        detail = e.read(300).decode("utf-8", "ignore")
        raise RuntimeError(f"HTTP {e.code}: {detail}") from e


def _parse(text):
    """חילוץ אובייקט JSON מתשובת מודל, גם אם עטוף ב-Markdown או בטקסט."""
    if not isinstance(text, str):
        raise ValueError("תשובת המודל אינה טקסט")
    decoder = json.JSONDecoder()
    for i, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, _end = decoder.raw_decode(text[i:])
        except ValueError:
            continue
        if isinstance(obj, dict):
            return obj
    raise ValueError("לא נמצא JSON בתשובת המודל")


def gemini(prompt):
    model = os.environ.get("GEMINI_MODEL") or "gemini-flash-latest"
    data = _post(
        f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent",
        {"contents": [{"parts": [{"text": prompt}]}],
         "generationConfig": {"responseMimeType": "application/json", "temperature": 0}},
        {"x-goog-api-key": os.environ["GEMINI_API_KEY"]})
    return "".join(p.get("text", "")
                   for p in data["candidates"][0]["content"]["parts"])


def _openai_style(url, key_env, model_env):
    def call(prompt):
        # אפשר רשימת מודלים מופרדת בפסיקים: מודל שמוגבל קצב (429)
        # או נכשל מעביר את הבקשה למודל הבא באותו ספק.
        models = [m.strip() for m in os.environ.get(model_env, "").split(",")
                  if m.strip()]
        if not models:
            raise KeyError(model_env)
        errors = []
        for model in models:
            try:
                data = _post(url, {"model": model, "temperature": 0,
                                   "messages": [{"role": "user",
                                                 "content": prompt}]},
                             {"authorization": "Bearer " + os.environ[key_env]})
                return data["choices"][0]["message"]["content"]
            except Exception as e:
                errors.append(f"{model}: {e}")
        raise RuntimeError(" | ".join(errors))
    return call


def claude(prompt):
    model = os.environ.get("CLAUDE_MODEL")
    if not model:
        raise KeyError("CLAUDE_MODEL")
    data = _post("https://api.anthropic.com/v1/messages",
                 {"model": model, "max_tokens": 8000,
                  "messages": [{"role": "user", "content": prompt}]},
                 {"x-api-key": os.environ["ANTHROPIC_API_KEY"],
                  "anthropic-version": "2023-06-01"})
    return "".join(b.get("text", "") for b in data["content"] if isinstance(b, dict))


# שם ספק -> (משתנה מפתח, משתנה מודל או None אם יש ברירת מחדל, פונקציה)
PROVIDERS = {
    "gemini": ("GEMINI_API_KEY", None, gemini),
    "groq": ("GROQ_API_KEY", "GROQ_MODEL",
             _openai_style("https://api.groq.com/openai/v1/chat/completions",
                           "GROQ_API_KEY", "GROQ_MODEL")),
    "openrouter": ("OPENROUTER_API_KEY", "OPENROUTER_MODEL",
                   _openai_style("https://openrouter.ai/api/v1/chat/completions",
                                 "OPENROUTER_API_KEY", "OPENROUTER_MODEL")),
    "claude": ("ANTHROPIC_API_KEY", "CLAUDE_MODEL", claude),
}


def available_providers(exclude=None):
    """ספקים שיש להם מפתח (ומודל, כשנדרש), לפי הסדר שהוגדר."""
    order = os.environ.get("PEARIM_PROVIDERS", "gemini,groq,openrouter,claude")
    out = []
    for name in (n.strip() for n in order.split(",")):
        if not name or name == exclude or name not in PROVIDERS:
            continue
        key_env, model_env, _fn = PROVIDERS[name]
        if not os.environ.get(key_env):
            continue
        if model_env and not os.environ.get(model_env):
            continue
        out.append(name)
    return out


def ask_json(prompt, exclude=None):
    """שולח פרומפט ומחזיר (dict, שם_ספק). exclude מדלג על ספק מסוים."""
    names = available_providers(exclude=exclude)
    if not names:
        if exclude:
            raise NoProviderError(f"אין ספק נוסף מלבד {exclude}")
        raise NoProviderError("לא הוגדר אף ספק עם מפתח (ומודל, כשנדרש)")
    errors = []
    for name in names:
        _key_env, _model_env, fn = PROVIDERS[name]
        try:
            result = _parse(fn(prompt))
            LAST_USED.append(name)
            return result, name
        except Exception as e:  # מכסה נגמרה, תקלה או תשובה פגומה: עוברים לבא
            errors.append(f"{name}: {e}")
    raise RuntimeError("כל הספקים נכשלו: " + " | ".join(errors))
