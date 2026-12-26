#!/usr/bin/env python3
"""Collects radio stations of every country into radio.json.gz, from the open database Radio Browser (radio-browser.info).

    python3 radio.py OUT
{"updated": epoch, "countries": {"il": [[id, name, stream, logo, tags, "1" for HLS], ...]}}, the most listened to first
"""
import collections
import gzip
import json
import re
import sys
import time
import urllib.request

SERVERS = ["https://de1.api.radio-browser.info", "https://de2.api.radio-browser.info", "https://all.api.radio-browser.info"]
CODES = {"gb": "uk"}  # as the app's country list has them
MOST = 120
DULL = {"ilstations", "hls", "ard", "radio", "music", "fm", "live", "24/7", "ad-free", "internet radio", "online radio"}  # tags that say nothing
CODECS = {"MP3", "AAC", "AAC+", "OGG", "FLAC", "UNKNOWN", ""}


def get(path):
    error = None
    for server in SERVERS:
        try:
            r = urllib.request.Request(server + path, headers={"User-Agent": "family-tv-app/1.0"})
            with urllib.request.urlopen(r, timeout=60) as f:
                return json.load(f)
        except (OSError, ValueError) as e:
            error = e
            time.sleep(2)
    raise error


def clean(s):
    return re.sub(r"\s+", " ", re.sub(r"[\u200e\u200f\u202a-\u202e\ufeff]", "", s or "")).strip(" -_|")


def stations(rows):
    out, names, urls = [], set(), set()
    for r in rows:
        name, url = clean(r["name"])[:60], (r.get("url_resolved") or r.get("url") or "").strip()
        key = re.sub(r"\W", "", name.lower())
        if (not key or key in names or url in urls or not url.startswith("http") or r.get("codec", "").upper() not in CODECS
                or re.search(r"\.(m3u|pls|asx|xspf)([?#]|$)", url, re.I)):
            continue
        names.add(key)
        urls.add(url)
        logo = (r.get("favicon") or "").strip()
        tags = [t for t in (clean(t).lower() for t in r.get("tags", "").split(",")) if 1 < len(t) < 25 and t not in DULL][:4]
        out.append([r["stationuuid"], name, url, logo if logo.startswith("http") and not logo.lower().endswith(".ico") else "", ",".join(tags), "1" if r.get("hls") else ""])
    return out[:MOST]


def main(path):
    countries, missed = {}, []
    codes = sorted({c["name"].upper() for c in get("/json/countrycodes") if re.fullmatch(r"[A-Za-z]{2}", c["name"])} - {"XX"})
    for code in codes:
        try:
            rows = get(f"/json/stations/search?countrycode={code}&hidebroken=true&order=clickcount&reverse=true&limit={MOST * 2}")
        except (OSError, ValueError) as e:
            missed.append(f"{code} {e}")
            continue
        if found := stations(rows):
            countries[CODES.get(code.lower(), code.lower())] = found
        time.sleep(0.3)
    total = sum(map(len, countries.values()))
    print(f"{len(countries)} countries, {total} stations, missed: {missed}")
    print(sorted(((c, len(s)) for c, s in countries.items()), key=lambda x: -x[1]))
    for c in ("il", "sy", "lb", "de"):
        print(c, [(s[1], s[4], bool(s[3]), s[5]) for s in countries.get(c, [])])
    print("tags", collections.Counter(t for v in countries.values() for s in v for t in s[4].split(",")).most_common(60))
    print("http only", sum(s[2].startswith("http:") for v in countries.values() for s in v))
    if len(countries) < 100 or len(missed) > 10 or "il" not in countries:
        sys.exit("Too little was collected; the previous file stays")
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump({"updated": int(time.time()), "countries": countries}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1])
