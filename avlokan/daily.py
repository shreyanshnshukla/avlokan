"""The day's picture for the public site: official warnings, rain, news.

Runs once every few hours on GitHub's computers, not on anyone's laptop. Every
source can fail on its own: what was read is written with its time, what could
not be read is named, and nothing is invented to fill a gap.

  warnings  SACHET, the National Disaster Management Authority's public feed of
            Common Alerting Protocol messages from IMD, CWC, GSI and the states
  rain      avlokan.landslide.rain, compared with each place's own monsoons
  news      headlines only, each with its publisher and a link to it

Earthquakes and world disaster alerts are read live by the page itself.
"""

from __future__ import annotations

import html
import json
import re
import xml.etree.ElementTree as ET
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from urllib.parse import urlparse

SACHET = "https://sachet.ndma.gov.in/cap_public_website/rss/rss_india.xml"
GDELT = "https://api.gdeltproject.org/api/v2/doc/doc"
FEEDS = {"The Landslide Blog": "https://eos.org/category/thelandslideblog/feed",
         "Mongabay India": "https://india.mongabay.com/feed/",
         "Down To Earth": "https://www.downtoearth.org.in/feed",
         "The Hindu": "https://www.thehindu.com/news/national/feeder/default.rss",
         "The Hindu, environment": "https://www.thehindu.com/sci-tech/energy-and-environment/feeder/default.rss",
         "The Hindu, Kerala": "https://www.thehindu.com/news/national/kerala/feeder/default.rss",
         "The Times of India": "https://timesofindia.indiatimes.com/rssfeeds/-2128936835.cms",
         "NDTV": "https://feeds.feedburner.com/ndtvnews-india-news",
         "Hindustan Times": "https://www.hindustantimes.com/feeds/rss/india-news/rssfeed.xml"}
AGENT = {"User-Agent": "Avlokan/1.0 (student project; +https://github.com/shreyanshnshukla/avlokan)",
         "Accept": "application/rss+xml, application/atom+xml, application/xml;q=0.9, application/json;q=0.9, */*;q=0.5"}
KEEP_DAYS = 60

STATES = ["Andaman and Nicobar", "Andhra Pradesh", "Arunachal Pradesh", "Assam", "Bihar", "Chandigarh", "Chhattisgarh", "Delhi", "Goa",
          "Gujarat", "Haryana", "Himachal Pradesh", "Jammu and Kashmir", "Jharkhand", "Karnataka", "Kerala", "Ladakh", "Lakshadweep",
          "Madhya Pradesh", "Maharashtra", "Manipur", "Meghalaya", "Mizoram", "Nagaland", "Odisha", "Puducherry", "Punjab", "Rajasthan",
          "Sikkim", "Tamil Nadu", "Telangana", "Tripura", "Uttar Pradesh", "Uttarakhand", "West Bengal"]
ALSO = {"orissa": "Odisha", "j&k": "Jammu and Kashmir", "jammu & kashmir": "Jammu and Kashmir", "jammu": "Jammu and Kashmir",
        "kashmir": "Jammu and Kashmir", "andaman & nicobar": "Andaman and Nicobar", "andaman": "Andaman and Nicobar",
        "tamilnadu": "Tamil Nadu", "pondicherry": "Puducherry", "uttaranchal": "Uttarakhand", "himachal": "Himachal Pradesh"}

SUBJECT = re.compile(r"\b(landslides?|landslips?|mudslides?|debris flow|cloudburst|floods?|flooding|flash flood|glacial lake|avalanches?|"
                     r"earthquakes?|quake|cyclones?|disaster (?:management|response|relief|mitigation)|ndrf|sdrf|subsidence)\b", re.I)
NOT_NEWS = re.compile(r"flood of|flooded with|landslide (?:win|victory|mandate|majority|verdict|triumph)|by a landslide|floods? (?:the )?"
                      r"(?:market|social media|internet)|floodlight|cricket|box office|election", re.I)
INDIA = re.compile(r"\b(india|indian|ndma|ndrf|himalayas?|western ghats|" + "|".join(map(re.escape, STATES)) +
                   r"|mumbai|chennai|kolkata|bengaluru|hyderabad|shimla|manali|kullu|mandi|chamoli|joshimath|kedarnath|uttarkashi|"
                   r"wayanad|idukki|darjeeling|srinagar|dehradun|guwahati)\b", re.I)


def fetch(url: str, params: dict | None = None, timeout: int = 40) -> bytes:
    import time

    import requests

    for wait in (6, 20, None):
        try:
            r = requests.get(url, params=params, headers=AGENT, timeout=timeout)
            if r.status_code not in (429, 502, 503) or wait is None:
                r.raise_for_status()
                return r.content
        except (requests.ConnectionError, requests.Timeout):
            if wait is None or timeout < 40:
                raise
        time.sleep(wait)
    raise RuntimeError("unreachable")


def parse(body: bytes):
    """Government feeds are not always clean XML: stray bytes before the
    start, control characters, a bare "&". Anything else is an error that
    shows what was sent instead."""
    try:
        return ET.fromstring(body)
    except ET.ParseError:
        text = body.decode("utf-8", "replace")
        start = min((i for i in (text.find("<?xml"), text.find("<rss"), text.find("<feed"), text.find("<alert"), text.find("<cap:")) if i >= 0), default=0)
        text = re.sub(r"[\x00-\x08\x0b\x0c\x0e-\x1f\ufffe\uffff]", "", text[start:])
        text = re.sub(r"^<\?xml[^>]*\?>", "", text).strip()
        text = re.sub(r"&(?!(?:amp|lt|gt|quot|apos|#\d+|#x[0-9a-fA-F]+);)", "&amp;", text)
        try:
            return ET.fromstring(text)
        except ET.ParseError as e:
            raise ValueError(f"not XML ({e}), {len(body)} bytes starting {plain(body[:400].decode('utf-8', 'replace'))[:160]!r}") from None


def plain(text: str | None) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", html.unescape(text or "")))).strip()


def when(text: str | None) -> datetime | None:
    if not text:
        return None
    for read in (parsedate_to_datetime, datetime.fromisoformat, lambda t: datetime.strptime(t, "%Y%m%dT%H%M%SZ")):
        try:
            t = read(text.strip())
            return (t if t.tzinfo else t.replace(tzinfo=timezone.utc)).astimezone(timezone.utc)
        except (TypeError, ValueError):
            pass
    return None


def tag(e) -> str:
    return e.tag.rsplit("}", 1)[-1]


def child(e, name: str) -> str:
    return next((plain("".join(c.itertext())) for c in e if tag(c) == name), "")


POST = re.compile(r'<a href="([^"]+)"[^>]*>(.*?)</a>.*?<span class="comments">([^<]*)</span>', re.S)


def items(body: bytes) -> list[dict]:
    """RSS or Atom entries, whatever their namespace. SACHET serves its feed
    already turned into a web page, so that form is read too."""
    if b'class="comments"' in body and b"FetchXMLFile" in body:
        text = body.decode("utf-8", "replace")
        text = text[text.find("<dl"):]
        return [{"title": plain(t), "link": html.unescape(u), "text": "", "by": "", "at": when(d)} for u, t, d in POST.findall(text)]
    out = []
    for e in parse(body).iter():
        if tag(e) in ("item", "entry"):
            link = child(e, "link") or next((c.get("href", "") for c in e if tag(c) == "link"), "")
            out.append({"title": child(e, "title"), "link": link, "text": child(e, "description") or child(e, "summary"),
                        "by": child(e, "author") or child(e, "creator"), "at": when(child(e, "pubDate") or child(e, "published")
                                                                                   or child(e, "updated") or child(e, "date"))})
    return out


def state_of(*texts: str) -> str:
    joined = " ".join(texts).lower()
    for s in STATES:
        if re.search(rf"\b{re.escape(s.lower())}\b", joined):
            return s
    return next((s for k, s in ALSO.items() if re.search(rf"(?<!\w){re.escape(k)}(?!\w)", joined)), "")


def read_cap(body: bytes) -> dict:
    """The parts of a CAP message a person needs, in English where there is any."""
    root = parse(body)
    if tag(root) != "alert":
        raise ValueError("not a CAP message")
    infos = [e for e in root if tag(e) == "info"]
    info = next((i for i in infos if child(i, "language").lower().startswith("en")), infos[0] if infos else root)
    return {"by": child(info, "senderName") or child(root, "sender"), "status": child(root, "status"), "kind": child(root, "msgType"),
            "event": child(info, "event"), "severity": child(info, "severity"), "urgency": child(info, "urgency"),
            "title": child(info, "headline") or child(info, "description"), "do": child(info, "instruction"),
            "until": when(child(info, "expires")), "from": when(child(info, "onset") or child(info, "effective") or child(root, "sent")),
            "areas": "; ".join(filter(None, (child(a, "areaDesc") for a in info if tag(a) == "area")))}


ORDER = {"Extreme": 0, "Severe": 1, "Moderate": 2, "Minor": 3}


def warnings(now: datetime, get=fetch, most: int = 160) -> list[dict]:
    posts = [p for p in items(get(SACHET)) if p["title"] or p["link"]]
    posts = [p for p in posts if not p["at"] or p["at"] > now - timedelta(days=2)][:most]

    def details(p):
        try:
            return read_cap(get(p["link"], timeout=25)) if p["link"].startswith("http") else {}
        except Exception:  # one unreadable message mustn't hide the others
            return {}

    with ThreadPoolExecutor(8) as pool:
        caps = list(pool.map(details, posts))
    out, seen = [], set()
    for p, c in zip(posts, caps):
        if c.get("status") not in (None, "", "Actual") or c.get("kind") == "Cancel" or (c.get("until") and c["until"] < now):
            continue
        title = p["title"] or c.get("title", "")
        if c.get("title", "").isascii() and not title.isascii():
            title = c["title"] or title                      # the same message in English, where the agency gives one
        by = (c.get("by") or p["by"]).replace("-", " ").strip()
        key = (title[:140], by)
        if not title or key in seen:
            continue
        seen.add(key)
        out.append({"title": title[:420], "by": by, "state": state_of(by, c.get("areas", ""), title), "event": c.get("event", ""),
                    "severity": c.get("severity", ""), "areas": c.get("areas", "")[:220], "do": c.get("do", "")[:300],
                    "at": stamp(c.get("from") or p["at"]), "until": stamp(c.get("until")), "link": p["link"]})
    out.sort(key=lambda w: w["at"] or "", reverse=True)
    out.sort(key=lambda w: ORDER.get(w["severity"], 4))
    return out


def reason(e: Exception) -> str:
    return f"{type(e).__name__} {str(e)[:260]}".strip()


def stamp(t: datetime | None) -> str | None:
    return t.isoformat(timespec="minutes") if t else None


def is_news(title: str, india: bool) -> bool:
    return bool(SUBJECT.search(title)) and not NOT_NEWS.search(title) and (india or bool(INDIA.search(title)))


def same(a: str, b: str) -> bool:
    """Two papers often run one agency story under nearly one headline."""
    x, y = (set(re.findall(r"\w{4,}", t.lower())) for t in (a, b))
    return len(x & y) >= 0.6 * max(1, min(len(x), len(y)))


def news(now: datetime, get=fetch, most: int = 24) -> tuple[list[dict], list[str]]:
    found, failed = [], []
    try:
        q = '(landslide OR cloudburst OR flood OR earthquake OR avalanche OR cyclone OR "disaster management") sourcecountry:IN sourcelang:english'
        body = json.loads(get(GDELT, {"query": q, "mode": "artlist", "format": "json", "maxrecords": 150, "timespan": "3d", "sort": "datedesc"}))
        for a in body.get("articles", []):
            title = re.sub(r"\s+([,.:;!?%'’])", r"\1", plain(a.get("title")))       # GDELT puts spaces around every sign
            title = re.sub(r"(\d), (\d{3})\b", r"\1,\2", re.sub(r"(?<=[a-z]) - (?=[a-z])", "-", title))
            found.append({"title": title, "link": a.get("url", ""), "by": a.get("domain", ""), "at": when(a.get("seendate")), "india": False})
    except Exception as e:
        failed.append(f"GDELT: {reason(e)}")
    for name, url in FEEDS.items():
        try:
            for p in items(get(url)):
                found.append({"title": p["title"], "link": p["link"], "by": name, "at": p["at"], "india": name.startswith("The Landslide")})
        except Exception as e:
            failed.append(f"{name}: {reason(e)}")
    if len(failed) == 1 + len(FEEDS):
        raise RuntimeError("; ".join(failed))
    found = [f for f in found if f["at"] and now - timedelta(days=21 if f["by"] in FEEDS else 3) < f["at"] <= now + timedelta(hours=1)
             and urlparse(f["link"]).scheme in ("http", "https") and is_news(f["title"], f["india"])]
    found.sort(key=lambda f: f["at"], reverse=True)
    out, per = [], {}
    for f in found:
        if len(out) < most and per.get(f["by"], 0) < 5 and not any(same(f["title"], o["title"]) for o in out):
            per[f["by"]] = per.get(f["by"], 0) + 1
            out.append({"title": f["title"][:200], "link": f["link"], "by": f["by"], "at": stamp(f["at"])})
    return out, failed


def collect(folder: Path, now: datetime | None = None, get=fetch, rain=None, previous: dict | None = None, log=print) -> dict:
    """Write today.json and history.json. A source that fails keeps what the
    last run read, if that is under a day old, marked with its own time."""
    now = now or datetime.now(timezone.utc)
    if rain is None:
        from .landslide.rain import update

        def rain(f):
            return update(f, now=now, log=log)

    folder.mkdir(parents=True, exist_ok=True)
    previous, out = previous or {}, {"at": stamp(now)}
    jobs = {"warnings": lambda: {"list": warnings(now, get)}, "rain": lambda: rain(folder),
            "news": lambda: dict(zip(("list", "failed"), news(now, get)))}
    for name, job in jobs.items():
        try:
            out[name] = {"ok": True, "at": stamp(now)} | job()
            log(f"{name}: read")
        except Exception as e:
            log(f"{name}: {type(e).__name__}: {str(e)[:200]}")
            old = previous.get(name) or {}
            fresh = old.get("at") and when(old["at"]) and now - when(old["at"]) < timedelta(hours=24)
            out[name] = (old if fresh else {"at": None}) | {"ok": False, "why": reason(e)}
    write(folder / "today.json", out)

    days = previous.get("history") or {}
    if out["warnings"]["ok"] or out["rain"]["ok"]:
        ist = (now + timedelta(hours=5, minutes=30)).date().isoformat()
        had = days.get(ist, {})
        rows = out["warnings"].get("list", []) if out["warnings"]["ok"] else None
        days[ist] = {"warnings": max(had.get("warnings") or 0, len(rows)) if rows is not None else had.get("warnings"),
                     "watch": sorted({p["district"] for p in out["rain"].get("places", []) if p["level"] >= 1} | set(had.get("watch", [])))}
    write(folder / "history.json", dict(sorted(days.items())[-KEEP_DAYS:]))
    return out


def write(path: Path, body) -> None:
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(body, ensure_ascii=False, indent=1), encoding="utf-8")
    tmp.replace(path)
