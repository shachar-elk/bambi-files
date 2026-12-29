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
import unicodedata
import urllib.request

SERVERS = ["https://de1.api.radio-browser.info", "https://de2.api.radio-browser.info", "https://all.api.radio-browser.info"]
CODES = {"gb": "uk"}  # as the app's country list has them
MOST = 120
DULL = {"ilstations", "hls", "ard", "radio", "music", "fm", "live", "24/7", "ad-free", "internet radio", "online radio"}  # tags that say nothing
CODECS = {"MP3", "AAC", "AAC+", "OGG", "FLAC", "UNKNOWN", ""}
MERGED = []  # (country, kept, left out)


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


# How a file is sent, which people add to the names
TECH = re.compile(r"\b(\d{2,3} ?(k|kb|kbps|kbit|kbits|kbit/s|kb/s)|128|192|256|320|mp3|aac\+?|aacp|he-?aac|ogg|opus|flac|hls|hq|lq|hd|stereo|stream|live|online|low|high)(?!\w)")
FREQUENCY = re.compile(r"(?<![\d.,])(\d{2,3}[.,]\d{1,2})(?![\d.,])")
# The same station under names that no rule would bring together
ALIASES = {"il": [  # the name to show, and the ones it goes by
    ("גלגלצ Galgalatz", r"(galgalatz|glglz|גלגלצ|גלגלצglglz)"),
    ("גלי צה״ל Galei Zahal", r"(galeizahal|galatz|glz|גלצ|גליצהל)"),
    ("כאן רשת ב Kan Bet", r"kan(reshet)?bet(כאן(רשת)?ב)?"),
    ("כאן 88 Kan 88", r"(kan|כאן)?88(כאן88)?"),
    ("אקו 99 ECO99FM", r"(אקו|radio)?eco99"),
    ("רדיו תל אביב Radio Tel Aviv 102FM", r"(תלאביבtelaviv|רדיותלאביב)102"),
]}
SERVED = re.compile(r"/(icecast\.audio|playlist\.m3u8)(?=$|\?)")  # one stream in two forms


def bare(url):
    url = re.sub(r"^https?://(www\.)?", "", url).split("#")[0]
    host, _, rest = url.partition("/")
    return re.sub(r":(80|443)$", "", host.lower()) + SERVED.sub("", "/" + rest).rstrip("/;")


def known(key, code):
    return next((name for name, pattern in ALIASES.get(code, []) if re.fullmatch(pattern, key)), "")


def same_name(name, code):
    """What is left of a name without technical words, and the frequencies in it."""
    n = "".join(c for c in unicodedata.normalize("NFKD", name.lower()) if not unicodedata.combining(c)).replace("\u0629", "\u0647")
    waves = {f.replace(",", ".") for f in FREQUENCY.findall(n)}
    k = TECH.sub(" ", FREQUENCY.sub(" ", n))
    k = re.sub(r"\W|_", "", re.sub(r"(\b|(?<=\d))(fm|mhz)\b", " ", k))
    k = known(k, code) or re.sub(r"^(radio|радио|اذاعه|راديو)(?=.{5})|(?<=.{5})(radio)$", "", k)
    return (k, waves) if len(k) > 2 else (re.sub(r"\W", "", n), set())


def stations(rows, code=""):
    """The first of each station, so the most listened to; what it lacks is taken from the others."""
    out, names, urls = [], collections.defaultdict(list), {}
    for r in rows:
        name, url = clean(r["name"])[:60], (r.get("url_resolved") or r.get("url") or "").strip()
        if (not re.sub(r"\W", "", name) or not url.startswith("http") or r.get("codec", "").upper() not in CODECS
                or re.search(r"\.(m3u|pls|asx|xspf)([?#]|$)", url, re.I)):
            continue
        logo = (r.get("favicon") or "").strip()
        logo = logo if logo.startswith("http") and not logo.lower().endswith(".ico") else ""
        tags = ",".join([t for t in (clean(t).lower() for t in r.get("tags", "").split(",")) if 1 < len(t) < 25 and t not in DULL][:4])
        key, waves = same_name(name, code)
        # The same name on two frequencies is usually two cities
        twin = urls.get(bare(url)) or next((s for s, w in names[key] if not w or not waves or w & waves), None)
        if twin:
            twin[3], twin[4] = twin[3] or logo, twin[4] or tags
            urls[bare(url)] = twin
            MERGED.append((code, twin[1], name))
            continue
        if any(key == a for a, _ in ALIASES.get(code, [])):
            name = key
        out.append([r["stationuuid"], name, url, logo, tags, "1" if r.get("hls") else ""])
        urls[bare(url)] = out[-1]
        names[key].append((out[-1], waves))
    return out[:MOST]


def main(path):
    countries, missed, video = {}, [], []
    codes = sorted({c["name"].upper() for c in get("/json/countrycodes") if re.fullmatch(r"[A-Za-z]{2}", c["name"])} - {"XX"})
    for code in codes:
        try:
            rows = get(f"/json/stations/search?countrycode={code}&hidebroken=true&order=clickcount&reverse=true&limit={MOST * 2}")
        except (OSError, ValueError) as e:
            missed.append(f"{code} {e}")
            continue
        video += [(code, r["name"]) for r in rows if "H.26" in r.get("codec", "").upper()]
        if found := stations(rows, code.lower()):
            countries[CODES.get(code.lower(), code.lower())] = found
        time.sleep(0.3)
    total = sum(map(len, countries.values()))
    print(f"{len(countries)} countries, {total} stations, missed: {missed}")
    print(sorted(((c, len(s)) for c, s in countries.items()), key=lambda x: -x[1]))
    for c in ("il", "sy", "lb", "de"):
        print(c, [(s[1], s[4], bool(s[3]), s[5]) for s in countries.get(c, [])])
    print(f"{len(MERGED)} repeats left out:", [m for m in MERGED if m[0] == "il"], MERGED[::15])
    print(f"{len(video)} with video:", video)
    print("tags", collections.Counter(t for v in countries.values() for s in v for t in s[4].split(",")).most_common(60))
    print("http only", sum(s[2].startswith("http:") for v in countries.values() for s in v))
    if len(countries) < 100 or len(missed) > 10 or "il" not in countries:
        sys.exit("Too little was collected; the previous file stays")
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump({"updated": int(time.time()), "countries": countries}, f, ensure_ascii=False, separators=(",", ":"))


if __name__ == "__main__":
    main(sys.argv[1])
