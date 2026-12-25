#!/usr/bin/env python3
"""Builds guide.json.gz, the programme guide the app reads, from two public guides of Israeli TV.

Output: {"updated": epoch, "channels": {"Kan11.il": [[start, end, title, description], ...]}}, times in seconds.
"""
import datetime as dt
import gzip
import json
import sys
import time
import urllib.request
import xml.etree.ElementTree as ET

RAW = "https://raw.githubusercontent.com/"
# (address, "name" or "id": how the table below names its channels). The first guide wins; the second fills gaps.
SOURCES = [
    (RAW + "amitu20/il-epg/main/epg.xml.gz", "name"),
    (RAW + "Niroba21/israel-epg/main/israel_epg.xml", "id"),
]
# iptv-org id: (name in the first guide, id in the second)
CHANNELS = {
    "Kan11.il": ("ערוץ כאן 11", "channel11.il"),
    "Keshet12.il": ("ערוץ קשת 12", "channel12.il"),
    "Channel13.il": ("ערוץ רשת 13", "channel13.il"),
    "Now14.il": ("ערוץ עכשיו 14", "channel14.il"),
    "i24NEWSHebrew.il": ("i24NEWS בעברית", "i24newshe.il"),
    "Channel16.il": ("ערוץ 16 - עושים חדשות", None),
    "Channel24.il": ("ערוץ 24", None),
    "Makan33.il": ("מכאן", "kan.il"),
    "KnessetChannel.il": ("כנסת 99", None),
    "Channel9.il": ("ערוץ 9", "channel9.il"),
    "KanEducational.il": ("כאן חינוכית", None),
    "5Sport.il": ("ספורט 5", "5SPORT.HD.il"),
    "5Plus.il": ("PLUS ספורט 5", "5PLUS.HD.il"),
    "5Live.il": ("LIVE ספורט 5", "5LIVE.HD.il"),
    "5Gold.il": ("GOLD ספורט 5", "5GOLD.il"),
    "5Stars.il": ("STARS ספורט 5", "5STARS.il"),
    "5Max.il": ("Sport 5 MAX", None),
    "5Sport4K.il": ("4K ספורט 5", None),
    "One.il": ("Sport ONE", "one.il"),
    "One2.il": ("Sport ONE2", "one2.il"),
    "OneEdge.il": ("Sport EDGE", None),
    "OneDoco.il": ("ONE Doco", None),
    "ArutzHaYeladim.il": ("ערוץ הילדים", None),
    "ArutzHaKochavim.il": ("ערוץ הכוכבים", None),
    "Junior.il": ("ערוץ ג'וניור", "juniorchannel.il"),
    "Logi.il": ("ערוץ לוגי", None),
    "Baby.il": ("ערוץ בייבי", "baby.il"),
    "Pele.il": ("ערוץ פלא", None),
    "Yalduti.il": ("ילדותי", None),
    "YaldutiSongs.il": ("שירי ילדותי", None),
    "Yoyo.il": ("ערוץ יויו", None),
    "FOMO.il": ("FOMO ערוץ", None),
    "APlusKids.il": ("A+", None),
    "ArutzHaTeva.il": ("ערוץ הטבע", None),
    "RealityChannel.il": ("ערוץ הריאליטי", "hotreality.il"),
    "VacationChannel.il": ("ערוץ הנופש", "hotnofesh.il"),
    "MusicIL.il": ("il ערוץ המוזיקה", None),
    "KaraokeChannel.il": ("ערוץ הקריוקי", None),
    "Foody.il": ("Foody", None),
    "Beautyz.il": ("Beautyz", None),
    "EretzNehederet.il": ("ערוץ ארץ נהדרת", None),
    "SavriMaranan.il": ("ערוץ סברי מרנן", None),
    "DailyDramaChannel.il": ("ערוץ דרמות יומיות", None),
    "VivaTelenovelas.il": ("ויוה טלנובלות", "viva.il"),
    "VivaIstanbul.il": ("ויוה איסטנבול", "vivaplus.il"),
    "HalaTV.il": (None, "hala.il"),
    "Hidabroot.il": ("ערוץ הידברות", None),
    "FreeTVFood.il": ("FreeTV - אוכל", None),
    "FreeTVDoco.il": ("FreeTV - דוקו", None),
    "FreeTVComedy.il": ("FreeTV - קומדיה", None),
    "FreeTVComedy2.il": ("FreeTV סדרות קומדיה 2", None),
    "FreeTVDrama.il": ("FreeTV - דרמה", None),
    "FreeTVLifestyle.il": ("FreeTV - לייף סטייל", None),
    "FreeTVMusic.il": ("FreeTV מוזיקה", None),
    "FreeTVSeriesGlobal.il": ("FreeTV Series Global", None),
    "FreeTVMovies10Stars.il": ("FreeTV Movies 10 STARS", None),
    "FreeTVMoviesAction.il": ("FreeTV Movies Action", None),
    "FreeTVMoviesComedy.il": ("FreeTV Movies Comedy", None),
    "FreeTVMoviesDrama.il": ("FreeTV Movies Drama", None),
    "FreeTVMoviesFamily.il": ("FreeTV Movies Family", None),
    "FreeTVMoviesFeelGood.il": ("FreeTV Movies FEEL GOOD", None),
    "FreeTVMoviesHorror.il": ("FreeTV Movies Horror", None),
    "FreeTVMoviesIsraeli.il": ("FreeTV Movies ישראלי", None),
    "FreeTVMoviesRomantic.il": ("FreeTV Movies ROMANTIC", None),
    "FreeTVMoviesThriller.il": ("FreeTV Movies THRILLER", None),
}


def squeeze(s):
    return " ".join((s or "").split())


def epoch(s):
    return int(dt.datetime.strptime(s if " " in s else s + " +0000", "%Y%m%d%H%M%S %z").timestamp())


def read(url, key):
    """{channel name or id: [(start, end, title, description)]}"""
    with urllib.request.urlopen(url, timeout=60) as r:
        data = r.read()
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    root = ET.fromstring(data)
    names = {}
    for c in root.iter("channel"):
        names[c.get("id")] = squeeze(c.findtext("display-name")) if key == "name" else c.get("id")
    out = {}
    for p in root.iter("programme"):
        if p.get("stop") and p.get("channel") in names:
            out.setdefault(names[p.get("channel")], []).append(
                (epoch(p.get("start")), epoch(p.get("stop")), squeeze(p.findtext("title")), squeeze(p.findtext("desc"))))
    return out


def tidy(rows, since, until):
    """In order, without repeats or overlaps, inside the window."""
    out = []
    for start, end, title, text in sorted((r for r in rows if r[2] and r[1] > r[0]), key=lambda r: r[0]):
        if out and start < out[-1][1]:
            if start == out[-1][0]:
                continue
            out[-1][1] = start
        out.append([start, end, title, "" if text == title else text])
    return [r for r in out if r[1] > since and r[0] < until]


def main(path):
    now = int(time.time())
    guides = []
    for url, key in SOURCES:
        try:
            guides.append(read(url, key))
        except Exception as e:  # one guide is enough
            print(f"{url}: {type(e).__name__} {e}")
            guides.append({})
    channels = {}
    for cid, names in CHANNELS.items():
        for guide, name in zip(guides, names):
            rows = tidy(guide.get(name, []), now - 3600, now + 60 * 3600)  # tomorrow ends at 5 in the morning
            if any(r[1] > now + 6 * 3600 for r in rows):  # skip a guide that has run dry
                channels[cid] = rows
                break
        on = next((r for r in channels.get(cid, []) if r[0] <= now < r[1]), None)
        print(f"{cid}: {len(channels.get(cid, []))} programmes, now: {on[2] if on else '-'}")
    print(f"{len(channels)} of {len(CHANNELS)} channels")
    if len(channels) < 10:
        sys.exit("Too little data; keeping the previous guide")
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump({"updated": now, "channels": channels}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "guide.json.gz")
