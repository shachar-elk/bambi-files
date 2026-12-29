"""Lists the countries that have channels right now, so that the app does not offer empty ones.

iptv-org publishes one playlist for each country that has channels, so the file names are the answer.
"""
import json
import re
import subprocess
import sys
import tempfile

SOURCE = "https://github.com/iptv-org/iptv"


def countries(names):
    """The two-letter codes among file names such as countries/fr.m3u."""
    return sorted({m[1] for n in names if (m := re.fullmatch(r"countries/([a-z]{2})\.m3u", n))})


def main(out):
    with tempfile.TemporaryDirectory() as d:
        # Only the names: none of the files is downloaded
        subprocess.run(["git", "clone", "-q", "--depth", "1", "--filter=blob:none", "--no-checkout", "-b", "gh-pages", SOURCE, d], check=True)
        names = subprocess.run(["git", "-C", d, "ls-tree", "-r", "--name-only", "HEAD", "countries/"], check=True, capture_output=True, text=True).stdout.splitlines()
    codes = countries(names)
    # Something is wrong with the source; the last good file stays
    if len(codes) < 100 or "il" not in codes:
        sys.exit(f"only {len(codes)} countries")
    with open(out, "w") as f:
        json.dump({"countries": codes}, f, separators=(",", ":"))
    print(len(codes), "countries")


if __name__ == "__main__":
    main(sys.argv[1])
