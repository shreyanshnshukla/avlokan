"""Turn one confirmed alert into something an office can act on.

Avlokan never sends anything by itself. It prepares the message and the
evidence; a named person confirms the finding, looks the message over and
sends it from their own mail. In India only official agencies may issue
disaster alerts, so this is written as a report *to* the office, and the CAP
file is marked Draft and Restricted so no system can mistake it for a warning
to the public.
"""

from __future__ import annotations

import base64
import io
import zipfile
from datetime import datetime, timezone
from email.message import EmailMessage
from email.policy import SMTP
from pathlib import Path
from xml.sax.saxutils import escape as x

import numpy as np

SENDABLE = {"landslide", "encroachment", "lake", "flood_exposure"}
SUBJECT = {"landslide": "Possible new landslide, please check on site", "encroachment": "Possible construction near a water body, please check on site",
           "lake": "Lake needs inspection", "flood_exposure": "New construction on flood-prone ground, please review"}


class NotReady(ValueError):
    pass


def check(a: dict) -> None:
    """Raise unless this alert may leave the building."""
    if a["kind"] not in SENDABLE:
        raise NotReady("This is a watch list for you, not a finding to send.")
    if a["past"]:
        raise NotReady("This is from the past record. Sending it now could be mistaken for a new emergency.")
    if a["status"] not in ("confirmed", "sent"):
        raise NotReady("Confirm the finding first. Nothing goes out unchecked.")


def confirmed_by(history: list[dict]) -> dict:
    return next((h for h in reversed(history) if h["status"] == "confirmed"), {"person": "", "note": "", "at": ""})


def message(a: dict, history: list[dict], reports) -> tuple[str, str]:
    """(subject, body) of the letter."""
    who = confirmed_by(history)
    where = f"https://www.google.com/maps?q={a['lat']},{a['lon']}"
    urgent = ("\n\nThe pictures are days to weeks old, so they can't show what is happening right now. If you know of people "
              "at risk there, please treat that as the priority.") if a["kind"] == "landslide" else ""
    body = f"""To the officer in charge,

I'm writing because satellite pictures show something at {a['place']} that I think your office should look at. {reports.ASK[a['kind']]}

Place: {a['lat']:.5f}, {a['lon']:.5f}
Map: {where}

What the pictures show
{reports.finding(a)}
{reports.basis(a)}

What I checked
{who['note']}

What this can't tell you
{reports.LIMITS[a['kind']]}{urgent}

This comes from Avlokan, a student project that studies free satellite images. It is not an official warning, and I haven't shared it with the public as one. The before and after pictures are in the attached report. If you've already dealt with this, or it turns out to be nothing, a short reply would help me improve it.

Thank you for your time.

{who['person']}
Reference: {a['id']}
"""
    return f"{SUBJECT[a['kind']]}: {a['place']}", body


def cap(a: dict, history: list[dict], reports, now: datetime | None = None) -> str:
    """The same facts in the Common Alerting Protocol 1.2, as a draft."""
    now = now or datetime.now(timezone.utc)
    stamp = now.strftime("%Y-%m-%dT%H:%M:%S-00:00")
    radius = max(0.2, (a.get("length_m") or 400) / 1000)
    return f"""<?xml version="1.0" encoding="UTF-8"?>
<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2">
  <identifier>{x(a['id'])}-{now:%Y%m%d%H%M%S}</identifier>
  <sender>avlokan-draft</sender>
  <sent>{stamp}</sent>
  <status>Draft</status>
  <msgType>Alert</msgType>
  <source>Avlokan, a student satellite project. Confirmed by {x(confirmed_by(history)['person'])}</source>
  <scope>Restricted</scope>
  <restriction>For the disaster management office only. Not an official alert and not for release to the public.</restriction>
  <info>
    <language>en-IN</language>
    <category>{'Geo' if a['kind'] == 'landslide' else 'Env'}</category>
    <event>{x('Possible landslide' if a['kind'] == 'landslide' else a['title'])}</event>
    <urgency>Unknown</urgency>
    <severity>Unknown</severity>
    <certainty>Possible</certainty>
    <headline>{x(a['title'])}, {x(a['place'])}</headline>
    <description>{x(reports.finding(a) + ' ' + reports.basis(a))}</description>
    <instruction>{x(reports.ASK[a['kind']])}</instruction>
    <area>
      <areaDesc>{x(a['place'])}</areaDesc>
      <circle>{a['lat']},{a['lon']} {radius:.2f}</circle>
    </area>
  </info>
</alert>
"""


def kml(a: dict) -> str:
    return (f'<?xml version="1.0" encoding="UTF-8"?><kml xmlns="http://www.opengis.net/kml/2.2"><Placemark>'
            f'<name>{x(a["title"])}</name><description>{x(a["place"])}, {x(a["period"])}</description>'
            f'<Point><coordinates>{a["lon"]},{a["lat"]},0</coordinates></Point></Placemark></kml>')


def close_up(folder: Path, frame: dict, lat: float, lon: float, half_m: float, marks: bool = False) -> str:
    """A square cut from a map picture around one place, as a data: address.
    With marks, what was detected is outlined."""
    from PIL import Image
    from pyproj import Transformer
    from scipy import ndimage

    im = Image.open(folder / frame["rgb"]).convert("RGB")
    to = Transformer.from_crs("EPSG:4326", "EPSG:3857", always_xy=True).transform
    (s, w), (n, e) = frame["bounds"]
    x0, y0 = to(w, s)
    x1, y1 = to(e, n)
    cx, cy = to(lon, lat)
    half = half_m / np.cos(np.radians(lat))
    px = im.width / (x1 - x0)
    c, r = (cx - x0) * px, (y1 - cy) * px
    h = half * px
    box = (int(max(c - h, 0)), int(max(r - h, 0)), int(min(c + h, im.width)), int(min(r + h, im.height)))
    cut = np.asarray(im.crop(box)).copy()
    k = max(1, round(480 / max(cut.shape[:2])))
    cut = np.repeat(np.repeat(cut, k, 0), k, 1)
    if marks and frame.get("classes"):
        m = np.asarray(Image.open(folder / frame["classes"]).convert("RGBA").crop(box))[..., 3] > 0
        m = np.repeat(np.repeat(m, k, 0), k, 1)
        cut[ndimage.binary_dilation(m, iterations=3) & ~ndimage.binary_dilation(m, iterations=1)] = (255, 60, 45)
    buf = io.BytesIO()
    Image.fromarray(cut).save(buf, "PNG")
    return "data:image/png;base64," + base64.b64encode(buf.getvalue()).decode()


def evidence(a: dict, history: list[dict], reports, report_html: str) -> bytes:
    """report.html opens anywhere and prints; the other two are for systems."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("report.html", report_html)
        z.writestr("place.kml", kml(a))
        z.writestr("cap-draft.xml", cap(a, history, reports))
    return buf.getvalue()


def email_file(a: dict, history: list[dict], reports, report_html: str, to: str) -> bytes:
    """A draft that desktop mail programs open ready to send."""
    subject, body = message(a, history, reports)
    m = EmailMessage(policy=SMTP)
    m["Subject"] = subject
    if to:
        m["To"] = to
    m["X-Unsent"] = "1"
    m.set_content(body)
    m.add_attachment(report_html.encode(), maintype="text", subtype="html", filename="report.html")
    m.add_attachment(cap(a, history, reports).encode(), maintype="application", subtype="xml", filename="cap-draft.xml")
    return m.as_bytes()


def one_file(html: str, css: str) -> str:
    """The report page with its style inside, so it works as an attachment."""
    return html.replace('<link rel=stylesheet href="/static/report.css">', f"<style>{css}</style>")


