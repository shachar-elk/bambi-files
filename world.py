#!/usr/bin/env python3
"""Builds the programme guides of countries other than Israel: guide-sy.json.gz, guide-de.json.gz…

    python3 world.py grab EPG OUT     collects, with the public tool github.com/iptv-org/epg that is checked out in EPG
    python3 world.py pack OUT OLD     fills the gaps in OUT from the previous guides in OLD

Same format as guide.json.gz. The channels are those the app shows; the tool and the app name them alike.
"""
import collections
import concurrent.futures
import glob
import gzip
import html
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import time

from guide import read, tidy

LISTS = "https://raw.githubusercontent.com/iptv-org/iptv/gh-pages/countries/%s.m3u"
# Country: the languages its viewers read, the best first
COUNTRIES = {c: "ar en fr" for c in "sy lb eg iq jo ps sa ae ma kw qa bh om ye dz tn ly sd".split()} | {
    "de": "de", "at": "de", "ch": "de fr it", "fr": "fr", "be": "nl fr", "nl": "nl", "lu": "fr de", "uk": "en", "ie": "en", "es": "es", "pt": "pt",
    "it": "it", "se": "sv", "dk": "da", "no": "no nb", "fi": "fi sv", "pl": "pl", "cz": "cs", "sk": "sk", "hu": "hu", "ro": "ro", "bg": "bg", "gr": "el",
    "cy": "el", "rs": "sr", "hr": "hr", "tr": "tr", "ru": "ru", "ua": "uk ru", "ge": "ka", "am": "hy", "az": "az",
    "us": "en", "ca": "en fr", "au": "en", "nz": "en", "br": "pt", "ar": "es", "mx": "es", "in": "hi en", "th": "th", "ph": "en",
}
MOST = 120  # channels in one country
GENERAL = {"General", "Family", "Entertainment", "Public"}
# These have Arabic titles and descriptions
FIRST = ["elcinema.com", "osn.com", "shahid.mbc.net", "sat.tv"]
# These asked for fewer requests: one at a time, with a rest between them
SLOW = {"sat.tv", "elcinema.com", "tv.nu", "tataplay.com", "tvplus.com.tr"}
# What the tool has without knowing which channel it is: (channel, site, the channel's name there, the site's id, language)
KNOWN = [
    ("MTVLebanon.lb", "elcinema.com", "MTV", "1296", "ar"),
    ("LBCInternational.lb", "elcinema.com", "LBCI", "1168", "ar"),
    ("SyriaTV.sy", "sat.tv", "Syria TV HD", "1#33#Syria TV HD", "en"),
    ("RojavaTV.sy", "sat.tv", "Rojava TV HD", "1#33#Rojava TV HD", "en"),
    ("HalabTodayTV.sy", "sat.tv", "حلب اليوم", "1#33#حلب اليوم", "ar"),
    ("AlMayadeenTV.lb", "sat.tv", "الميادين", "1#33#الميادين", "ar"),
    ("TahaTV.lb", "sat.tv", "طه", "1#33#طه", "ar"),
    ("Noursat.lb", "sat.tv", "نورسات", "1#33#نورسات", "ar"),
    ("NourElShabeb.lb", "sat.tv", "نورسات الشباب", "1#33#نورسات الشباب", "ar"),
    ("NourAlKoddass.lb", "sat.tv", "نور القداس", "1#33#نور القداس", "ar"),
    ("NoursatEnglish.lb", "sat.tv", "Noursat English", "2#53#Noursat English", "en"),
    ("PalestineAlYawm.lb", "sat.tv", "فلسطين اليوم", "1#33#فلسطين اليوم", "ar"),
]

# The same moment for every channel, so that a page that lists many of them is asked for once
TODAY = time.strftime("%Y-%m-%dT%H:00:00Z", time.gmtime())

Source = collections.namedtuple("Source", "site id lang name feed")


def attrs(tag):
    return {k: html.unescape(v) for k, v in re.findall(r'([\w-]+)="([^"]*)"', tag)}


def wanted():
    """{country: [(channel, feed)]}, those that the app would show first."""
    out = {}
    for c in COUNTRIES:
        try:
            text = subprocess.run(["curl", "-sfL", "-m", "40", "--retry", "2", LISTS % c], capture_output=True, check=True).stdout.decode()
        except subprocess.CalledProcessError as e:
            print(f"{c}: no list ({e.returncode})")
            continue
        found = {}
        for line in text.splitlines():
            if line.startswith("#EXTINF"):
                a = attrs(line)
                cid, _, feed = a.get("tvg-id", "").partition("@")
                if cid and cid not in found and not cid.endswith(".il"):
                    groups = set(a.get("group-title", "").split(";"))
                    found[cid] = (0 if groups & GENERAL else 1 if "News" in groups else 2, feed)
        out[c] = [(cid, f) for cid, (_, f) in sorted(found.items(), key=lambda x: x[1][0])]
    return out


def sources(epg):
    """{channel: [Source]}, without the sites that the tool reports as broken."""
    broken = set(re.findall(r'sites/([^"]+)">.*🔴', (epg / "SITES.md").read_text()))
    out = collections.defaultdict(list)
    for cid, site, name, sid, lang in KNOWN:
        out[cid].append(Source(site, sid, lang, name, ""))
    for f in glob.glob(str(epg / "sites/*/*.channels.xml")):
        for tag, name in re.findall(r"(<channel [^>]*>)([^<]*)<", pathlib.Path(f).read_text()):
            a = attrs(tag)
            cid, _, feed = a.get("xmltv_id", "").partition("@")
            if cid and a["site"] not in broken:
                out[cid].append(Source(a["site"], a["site_id"], a.get("lang", ""), html.unescape(name), feed))
    return out


def ranked(cid, feed, langs, options, size):
    def key(s):
        return (langs.index(s.lang) if s.lang in langs else len(langs), FIRST.index(s.site) if "ar" in langs and s.site in FIRST else len(FIRST),
                s.feed != feed, -size[s.site])
    best = {}
    for s in sorted(options, key=key):
        best.setdefault(s.site, s)
    return list(best.values())


def grab_site(epg, site, jobs, minutes):
    """{channel: rows} from one site; empty when it does not answer."""
    esc = lambda s: html.escape(s, quote=True)
    work = epg / f"bambi-{site}"
    pathlib.Path(f"{work}.channels.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<channels>\n' + "".join(
        f'  <channel site="{esc(s.site)}" site_id="{esc(s.id)}" lang="{esc(s.lang)}" xmltv_id="{esc(cid)}">{esc(s.name)}</channel>\n' for cid, s in jobs) + "</channels>\n")
    out = pathlib.Path(f"{work}.xml")
    out.unlink(missing_ok=True)
    began = time.time()
    with open(f"{work}.log", "w") as log:
        p = subprocess.Popen(["npm", "run", "grab", "---", f"--channels={work}.channels.xml", f"--output={out}", "--days=2", "--timeout=20000"] + (["--maxConnections=1", "--delay=3000"] if site in SLOW else ["--maxConnections=2"]),
                             cwd=epg, env={**os.environ, "CURR_DATE": TODAY}, stdout=log, stderr=log, start_new_session=True)
        try:
            p.wait(minutes * 60)
        except subprocess.TimeoutExpired:
            os.killpg(p.pid, signal.SIGKILL)
    try:
        got = {k: v for k, v in read(out.absolute().as_uri(), "id").items() if v}
    except Exception as e:
        got = {}
        print(f"  {site}: {type(e).__name__}")
    said = pathlib.Path(f"{work}.log").read_text()
    why = collections.Counter(re.findall(r"ERR: (.{1,80})", said)).most_common(2) or ("" if got else said[-300:].replace("\n", " | "))
    print(f"  {site}: {len(got)} of {len(jobs)} channels in {time.time() - began:.0f} s {why or ''}", flush=True)
    return got


NOTHING = re.compile(r"غير متاح|^(to be announced|tba|no information.*|no programme.*|n/a)$", re.I)


def live(rows, now):
    """Empty when the site only fills the place: says that it has no guide, or repeats one title all day."""
    rows = [[a, b, t, d[:300]] for a, b, t, d in tidy([r for r in rows if not NOTHING.search(r[2])], now - 3600, now + 60 * 3600)]
    return rows if len({r[2] for r in rows}) > 1 and any(r[1] > now + 3 * 3600 for r in rows) else []


def grab(epg, out):
    now = int(time.time())
    lists, known = wanted(), sources(epg)
    size = collections.Counter(s.site for ids in lists.values() for cid, _ in ids for s in {x.site: x for x in known.get(cid, [])}.values())
    chosen = {c: [cid for cid, _ in ids if cid in known][:MOST] for c, ids in lists.items()}
    options = {}
    for c, ids in lists.items():
        for cid, feed in ids:
            if cid in chosen[c] and cid not in options:
                options[cid] = ranked(cid, feed, COUNTRIES[c].split(), known[cid], size)
    print(f"{len(options)} channels")
    guide = {}
    for attempt, minutes in enumerate((14, 8)):  # whoever got nothing is asked for at another site
        by_site = collections.defaultdict(list)
        for cid, o in options.items():
            if cid not in guide and len(o) > attempt:
                by_site[o[attempt].site].append((cid, o[attempt]))
        with concurrent.futures.ThreadPoolExecutor(8) as pool:
            for got in pool.map(lambda x: grab_site(epg, x[0], x[1], minutes), sorted(by_site.items(), key=lambda x: -len(x[1]))):
                guide.update({cid: r for cid, rows in got.items() if (r := live(rows, now))})
    out.mkdir(parents=True, exist_ok=True)
    for c, ids in lists.items():
        save(out / f"guide-{c}.json.gz", now, {cid: guide[cid] for cid in chosen[c] if cid in guide})
        print(f"{c}: {sum(cid in guide for cid in chosen[c])} with a guide, {len(chosen[c])} looked for, {len(ids)} channels")


def save(path, now, channels):
    with gzip.open(path, "wt", encoding="utf-8") as f:
        json.dump({"updated": now, "channels": channels}, f, ensure_ascii=False, separators=(",", ":"))


def pack(out, old):
    now, some = int(time.time()), 0
    for f in sorted(out.glob("guide-*.json.gz")):
        channels = json.load(gzip.open(f))["channels"]
        new = len(channels)
        try:
            before = json.load(gzip.open(old / f.name))["channels"]
        except (OSError, ValueError, KeyError):
            before = {}
        for cid, rows in before.items():
            if cid in channels:  # some sites leave out what has already begun
                first = channels[cid][0][0]
                channels[cid] = [[a, min(b, first), t, d] for a, b, t, d in rows if a < first and b > now - 3600] + channels[cid]
            elif rows := live(rows, now):
                channels[cid] = rows
        print(f"{f.name}: {new} new, {len(channels) - new} kept, {f.stat().st_size // 1024} KB")
        if channels:
            some += 1
            save(f, now, channels)
        else:
            f.unlink()
    if not some:
        sys.exit("Nothing was collected")


if __name__ == "__main__":
    {"grab": grab, "pack": pack}[sys.argv[1]](*(pathlib.Path(p).resolve() for p in sys.argv[2:]))
