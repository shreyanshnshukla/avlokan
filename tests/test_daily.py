"""The daily collector, with made-up feeds: no network."""

import json
from datetime import datetime, timedelta, timezone

import pytest

from avlokan import daily

NOW = datetime(2026, 12, 27, 6, 0, tzinfo=timezone.utc)
RSS = """<?xml version="1.0"?><rss version="2.0"><channel><title>x</title>{}</channel></rss>"""
CAP = """<alert xmlns="urn:oasis:names:tc:emergency:cap:1.2"><sender>x@y</sender><sent>2026-12-27T08:00:00+05:30</sent>
<status>{status}</status><msgType>Alert</msgType>
<info><language>hi</language><event>भूस्खलन</event><severity>Severe</severity><headline>हिंदी</headline></info>
<info><language>en-IN</language><event>Landslide</event><severity>Severe</severity><expires>{until}</expires>
<senderName>Uttarakhand SDMA</senderName><headline>Landslide likely</headline><instruction>Leave steep slopes.</instruction>
<area><areaDesc>Chamoli</areaDesc></area></info></alert>"""


def post(title, link, by="IMD", at="Sun, 27 Dec 2026 05:00:00 GMT"):
    return f"<item><title>{title}</title><link>{link}</link><author>{by}</author><pubDate>{at}</pubDate></item>"


def web(pages):
    def get(url, params=None, timeout=0):
        if url not in pages:
            raise ConnectionError(url)
        return pages[url].encode()
    return get


def test_a_warning_keeps_its_agency_state_and_end():
    get = web({daily.SACHET: RSS.format(post("Landslide likely in Chamoli", "http://s/1", "SDMA") + post("Rain likely over Kerala", "http://s/2")),
               "http://s/1": CAP.format(status="Actual", until="2026-12-27T20:00:00+05:30")})
    a, b = daily.warnings(NOW, get)
    assert (a["by"], a["state"], a["severity"], a["event"]) == ("Uttarakhand SDMA", "Uttarakhand", "Severe", "Landslide")
    assert a["until"] == "2026-12-27T14:30+00:00" and a["do"] == "Leave steep slopes."
    assert b["state"] == "Kerala" and b["severity"] == ""       # its details could not be read; the title still shows


def test_ended_drills_and_repeats_are_left_out():
    get = web({daily.SACHET: RSS.format(post("Old", "http://s/1") + post("Drill", "http://s/2") + post("Same", "http://s/3") + post("Same", "http://s/3")
                                        + post("Stale", "http://s/4", at="Thu, 24 Dec 2026 05:00:00 GMT")),
               "http://s/1": CAP.format(status="Actual", until="2026-12-27T08:00:00+05:30"),
               "http://s/2": CAP.format(status="Exercise", until="2026-12-28T08:00:00+05:30")})
    assert [w["title"] for w in daily.warnings(NOW, get)] == ["Same"]


@pytest.mark.parametrize("title,india,keep", [
    ("Landslide blocks Badrinath highway in Chamoli", False, True), ("BJP wins by a landslide in Assam", False, False),
    ("Flood of complaints in Delhi", False, False), ("Earthquake shakes Peru", False, False),
    ("The Junlian rock avalanche landslide", True, True), ("Shimla hotels full for New Year", False, False)])
def test_what_counts_as_news(title, india, keep):
    assert daily.is_news(title, india) is keep


def test_one_story_in_two_papers_is_shown_once():
    arts = [{"title": t, "url": u, "domain": d, "seendate": "20261227T040000Z"} for t, u, d in [
        ("Landslide blocks Badrinath highway near Joshimath", "https://a.in/1", "a.in"),
        ("Badrinath highway blocked : landslide near Joshimath", "https://b.in/1", "b.in"),
        ("Earthquake of 4.1 shakes Uttarkashi", "javascript:alert(1)", "c.in")]]
    got, failed = daily.news(NOW, web({daily.GDELT: json.dumps({"articles": arts})}))
    assert len(got) == 1 and got[0]["link"].startswith("https://") and len(failed) == len(daily.FEEDS)


def test_a_dead_source_keeps_yesterdays_reading_for_a_day_and_says_so(tmp_path):
    old = daily.stamp(NOW - timedelta(hours=5))
    before = {"warnings": {"ok": True, "at": old, "list": [{"title": "kept"}]}, "news": {"ok": True, "at": daily.stamp(NOW - timedelta(hours=30)), "list": [1]},
              "history": {"2026-12-26": {"warnings": 90, "watch": []}}}
    rain = {"places": [{"district": "Kullu", "level": 2}, {"district": "Pune", "level": 0}]}
    got = daily.collect(tmp_path, NOW, web({}), lambda f: rain, before, log=lambda m: None)
    assert got["warnings"]["ok"] is False and got["warnings"]["at"] == old and got["warnings"]["list"][0]["title"] == "kept"
    assert "list" not in got["news"] and got["rain"]["ok"]
    days = json.loads((tmp_path / "history.json").read_text())
    assert list(days) == ["2026-12-26", "2026-12-27"] and days["2026-12-27"] == {"warnings": None, "watch": ["Kullu"]}


def test_untidy_feeds_are_still_read_and_a_blocked_page_is_named():
    tidy = RSS.format(post("Rain & wind likely", "http://s/1?a=1&b=2")).encode()
    assert daily.items(b"\n\xef\xbb\xbf  " + tidy + b"\x00")[0]["title"] == "Rain & wind likely"
    with pytest.raises(ValueError, match="Request Rejected"):
        daily.items(b"<html><title>Request Rejected</title><br>")


def test_the_national_feed_as_it_is_really_sent():
    from pathlib import Path

    got = daily.items((Path(__file__).parent / "data" / "sachet.html").read_bytes())
    assert len(got) == 4 and all(g["at"] and "FetchXMLFile?identifier=" in g["link"] for g in got)
    assert got[2]["title"].startswith("Moderate Thunderstorms with Hail") and daily.state_of(got[2]["title"]) == "Punjab"
