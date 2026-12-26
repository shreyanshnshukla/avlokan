"""The printable report for one alert. It is a request for inspection, and
says so; until someone confirms the finding it is stamped as a draft."""

from __future__ import annotations

from datetime import date
from html import escape

DEPARTMENT = {"lake": "Lake and water-body conservation, municipal corporation",
              "encroachment": "Building permission and town planning, municipal corporation",
              "flood_exposure": "District disaster management authority",
              "landslide": "District emergency operations centre"}
ASK = {"lake": "Please inspect the lake and record what is covering or lowering the open water.",
       "encroachment": "Please check on site whether this construction has permission, and whether the zone boundary applies.",
       "flood_exposure": "Please review drainage and building conditions for new construction in this area before the monsoon.",
       "landslide": "Please have the slope checked on site, look for homes, roads and streams in its path, and tell the "
                    "Geological Survey of India if it is a landslide."}
LIMITS = {
    "lake": "Satellites see the surface only. They can't tell water hyacinth from natural marsh plants, measure depth, "
            "or say why the water fell. Figures cover the outline where water has been recorded since 1984.",
    "encroachment": "Satellites can see that something was built, not whether it was permitted. At 10 m per pixel single "
                    "small buildings can be missed, and bare or paved ground can be mistaken for building. The "
                    "water-body buffer used here is a working value, not a legal one.",
    "flood_exposure": "This is a screening estimate from radar history and terrain, not an engineering flood model.",
    "landslide": "The satellite sees plants vanish from a slope. A landslide does that, and so can a new road, a quarry, a "
                 "cleared plantation or a fire. It can't see cracks, slow movement or anything under cloud, and it can't "
                 "say whether the slope is still moving."}
STATUS = {"new": "Not reviewed", "checking": "Being checked", "confirmed": "Confirmed", "dismissed": "Dismissed",
          "sent": "Report sent", "resolved": "Resolved"}


def number(v, unit) -> str:
    return f"{v:,.0f}{unit}" if unit == "%" else f"{v:,.0f} {unit}" if v >= 100 or v == int(v) else f"{v:,.1f} {unit}"


def nice(day: str) -> str:
    d = date.fromisoformat(day)
    return f"{d.day} {d:%b %Y}"


def finding(a: dict) -> str:
    """The finding in one or two sentences. Shared by the page and the email."""
    parts = []
    for m in a["measures"]:
        text = f"{m['name']}: {number(m['value'], m['unit'])}"
        if m["usual"] is not None:
            text += f" (usual for the season: {number(m['usual'], m['unit'])})"
        parts.append(text)
    if a.get("zone"):
        parts.append(f"Zone: {a['zone']}")
    return ". ".join(parts) + "."


def basis(a: dict) -> str:
    if a["kind"] == "lake":
        ys = a["compared_years"]
        return (f"{a['images']} clear Sentinel-2 images from {nice(a['first_date'])} to {nice(a['last_date'])}, compared "
                f"with the same season in {ys[0]} to {ys[-1]}.")
    if a["kind"] == "encroachment":
        conf = f" Model confidence {a['confidence']:.0%}." if a.get("confidence") else ""
        return f"Yearly 10 m maps of built-up land; the spot first appears as built in {a['year']} and stays built.{conf}"
    if a["kind"] == "landslide":
        return (f"Cloud-free Sentinel-2 pictures up to {nice(a['pictures'][0])} and up to {nice(a['pictures'][1])}, the same "
                f"months of two years, with Copernicus elevation data. Evidence: {a['evidence']}.")
    return "Sentinel-1 radar passes over past monsoons, combined with Copernicus elevation data."


def render(a: dict, status: str, history: list[dict], frames: list[dict], base: str) -> str:
    e = escape
    past = a["kind"] == "landslide" and a["past"]
    draft = not past and status not in ("confirmed", "sent", "resolved")
    pics = ""
    if frames:
        pics = "<div class=pics>" + "".join(
            f"<figure><img src='{e(f.get('src') or base + f['rgb'])}' alt='Satellite picture of {e(a['place'])}'>"
            f"<figcaption>{e(nice(f['date']))}</figcaption></figure>" for f in frames) + "</div>"
    log = "".join(f"<tr><td>{e(h['at'][:16].replace('T', ' '))} UTC<td>{e(STATUS[h['status']])}<td>{e(h['person'])}"
                  f"<td>{e(h['note'])}" for h in history) or "<tr><td colspan=4>No decision recorded yet."
    where = f"https://www.google.com/maps?q={a['lat']},{a['lon']}"
    return f"""<!doctype html><html lang=en><meta charset=utf-8><meta name=viewport content="width=device-width">
<title>{e(a['place'])}, {e(a['period'])}</title><link rel=stylesheet href="/static/report.css">
<main>{'<p class=draft>A past disaster, used to test the method. Not for sending.</p>' if past else ''}{'<p class=draft>Draft. Nobody has confirmed this finding yet, so it should not be sent.</p>' if draft else ''}
<header><p>Avlokan inspection request</p><h1>{e(a['title'])}</h1>
<p>{e(a['place'])}, {e(a['period'])}</p></header>
<dl><dt>To<dd>{e(DEPARTMENT[a['kind']])}<dt>Location<dd><a href="{e(where)}">{a['lat']:.5f}, {a['lon']:.5f}</a>
<dt>Finding<dd>{e(finding(a))}<dt>Based on<dd>{e(basis(a))}<dt>Request<dd>{e(ASK[a['kind']])}</dl>
{pics}<h2>What this can't tell you</h2><p>{e(LIMITS[a['kind']])}</p>
<h2>Record of decisions</h2><table><tr><th>When<th>Status<th>Person<th>Note{log}</table>
<footer>Reference {e(a['id'])}. Contains modified Copernicus Sentinel data. Water outline: JRC Global Surface Water.
{'Ground: Copernicus DEM.' if a['kind'] == 'landslide' else ''}
{'Land cover: Impact Observatory, Microsoft and Esri, CC BY 4.0.' if a['kind'] != 'lake' else ''}</footer></main></html>"""
