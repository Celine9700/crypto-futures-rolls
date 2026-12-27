"""Download the public Binance archive files this study needs and verify each checksum.

Files stay zipped in data/raw. Monthly files are used, plus one-minute index
prices for each expiry day. Nothing here reads a price.
"""
import datetime as dt
import hashlib
import json
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import zipfile
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "raw"
LIST = "https://s3-ap-northeast-1.amazonaws.com/data.binance.vision?delimiter=/&prefix="
FILES = "https://data.binance.vision/"
HEADERS = {"User-Agent": "research-download/1.0"}
FIRST, LAST = "2020-06", "2026-11"
COINS = ["BTC", "ETH", "ADA", "BCH", "BNB", "DOT", "EOS", "ETC", "FIL", "LINK", "LTC", "SOL", "TRX", "XRP"]


def get(url, tries=6):
    for i in range(tries):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=60) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return None
            if e.code not in (418, 429, 500, 502, 503) or i == tries - 1:
                raise
        except (urllib.error.URLError, TimeoutError, ConnectionError):
            if i == tries - 1:
                raise
        time.sleep(2 ** i)


def listing(prefix):
    out, marker = [], ""
    while True:
        url = LIST + urllib.parse.quote(prefix) + ("&marker=" + urllib.parse.quote(marker) if marker else "")
        text = get(url).decode()
        keys = re.findall(r"<Key>([^<]+)</Key>", text) + re.findall(r"<CommonPrefixes><Prefix>([^<]+)</Prefix>", text)
        out += keys
        if "<IsTruncated>true" not in text:
            return out
        found = re.search(r"<NextMarker>([^<]+)", text)
        marker = found.group(1) if found else max(keys)


def expiry_of(symbol):
    return dt.datetime.strptime(symbol.rsplit("_", 1)[1], "%y%m%d").date()


def dated_symbols():
    um = [k.split("/")[-2] for k in listing("data/futures/um/monthly/klines/")]
    cm = [k.split("/")[-2] for k in listing("data/futures/cm/monthly/klines/")]
    um = [s for s in um if re.fullmatch(r"(BTC|ETH)USDT_\d{6}", s)]
    cm = [s for s in cm if re.fullmatch(r"(%s)USD_\d{6}" % "|".join(COINS), s)]
    return um, cm


def wanted():
    um, cm = dated_symbols()
    prefixes, extra = [], []
    for venue, symbols in (("um", um), ("cm", cm)):
        for s in symbols:
            prefixes.append((f"data/futures/{venue}/monthly/klines/{s}/1h/", expiry_of(s).strftime("%Y-%m")))
            pair, day = s.split("_")[0], expiry_of(s)
            if day <= dt.date(2026, 11, 30):
                extra.append(f"data/futures/{venue}/daily/indexPriceKlines/{pair}/1m/{pair}-1m-{day}.zip")
    for c in ("BTC", "ETH"):
        prefixes.append((f"data/futures/um/monthly/klines/{c}USDT/1h/", LAST))
        prefixes.append((f"data/futures/um/monthly/fundingRate/{c}USDT/", LAST))
    for c in COINS:
        prefixes.append((f"data/spot/monthly/klines/{c}USDT/1h/", LAST))
        prefixes.append((f"data/futures/cm/monthly/klines/{c}USD_PERP/1h/", LAST))
        prefixes.append((f"data/futures/cm/monthly/indexPriceKlines/{c}USD/1h/", LAST))
        prefixes.append((f"data/futures/cm/monthly/fundingRate/{c}USD_PERP/", LAST))

    def one(item):
        prefix, last = item
        return [k for k in listing(prefix) if k.endswith(".zip") and FIRST <= k[-11:-4] <= min(last, LAST)]
    with ThreadPoolExecutor(12) as pool:
        keys = [k for ks in pool.map(one, prefixes) for k in ks]
    return sorted(set(keys + extra))


def fetch(key):
    path = RAW / key.removeprefix("data/")
    if path.exists():
        return key, "kept"
    sums = get(FILES + key + ".CHECKSUM")
    body = get(FILES + key)
    if sums is None or body is None:
        return key, "missing"
    if hashlib.sha256(body).hexdigest() != sums.split()[0].decode():
        return key, "bad checksum"
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_suffix(".part")
    part.write_bytes(body)
    part.replace(path)
    return key, "ok"


def fill_gaps():
    """Some monthly files lack whole days that exist as daily files. Only timestamps are read."""
    series = {}
    for path in RAW.rglob("*-1h-*.zip"):
        if "monthly" in path.parts:
            series.setdefault(path.parent, []).append(path)
    keys = []
    for folder, paths in series.items():
        days = set()
        for path in paths:
            with zipfile.ZipFile(path) as z:
                for line in z.read(z.namelist()[0]).splitlines():
                    stamp = line.split(b",", 1)[0]
                    if stamp.isdigit():
                        t = int(stamp)
                        days.add((t // 1000 if t > 10**14 else t) // 86_400_000)
        for d in sorted(set(range(min(days), max(days))) - days):
            day = dt.date(1970, 1, 1) + dt.timedelta(days=d)
            symbol = folder.parent.name
            if symbol[-6:].isdigit() and day > expiry_of(symbol):
                continue
            keys.append("data/" + folder.relative_to(RAW).as_posix().replace("/monthly/", "/daily/") + f"/{symbol}-1h-{day}.zip")
    return keys


def api_rows(url, key, start, end):
    rows, t = [], start
    while t < end:
        page = json.loads(get(f"{url}&startTime={t}&endTime={end}&limit=1000"))
        if not page:
            break
        rows += page
        t = page[-1][key] + 1
        time.sleep(0.7)
    return rows


def extras():
    """Coin-margined funding is only partly archived, so the public endpoint fills the rest."""
    out = ROOT / "data" / "api"
    out.mkdir(parents=True, exist_ok=True)
    start = int(dt.datetime(2020, 8, 1, tzinfo=dt.timezone.utc).timestamp() * 1000)
    end = int(dt.datetime(2026, 12, 1, tzinfo=dt.timezone.utc).timestamp() * 1000) - 1
    for c in COINS:
        path = out / f"funding_{c}USD_PERP.json"
        if not path.exists():
            url = f"https://dapi.binance.com/dapi/v1/fundingRate?symbol={c}USD_PERP"
            path.write_text(json.dumps(api_rows(url, "fundingTime", start, end)))
    for host, pairs in (("fapi", ["BTCUSDT", "ETHUSDT"]), ("dapi", [c + "USD" for c in COINS])):
        for p in pairs:
            path = out / f"delivery_{p}.json"
            if not path.exists():
                path.write_bytes(get(f"https://{host}.binance.com/futures/data/delivery-price?pair={p}"))
    path = out / "DTB3.csv"
    if not path.exists():
        # This server does not answer Python's client, so curl fetches the one small file.
        url = "https://fred.stlouisfed.org/graph/fredgraph.csv?id=DTB3&cosd=2020-06-01&coed=2026-11-30"
        subprocess.run(["curl", "-sSf", "-m", "60", "-o", str(path), url], check=True)


if __name__ == "__main__":
    extras()
    keys = wanted()
    print(len(keys), "files wanted", flush=True)
    with ThreadPoolExecutor(16) as pool:
        results = list(pool.map(fetch, keys))
        # A few daily index files were never published. The monthly file holds the same minutes.
        absent = [k for k, status in results if status == "missing" and "/daily/" in k]
        monthly = sorted({k[:-7].replace("/daily/", "/monthly/") + ".zip" for k in absent})
        results = [r for r in results if r[0] not in absent] + list(pool.map(fetch, monthly))
        results += list(pool.map(fetch, fill_gaps()))
    counts, problems = {}, [r for r in results if r[1] not in ("ok", "kept")]
    for _, status in results:
        counts[status] = counts.get(status, 0) + 1
    print(counts, *problems, sep="\n")
    (ROOT / "data" / "download.json").write_text(json.dumps({"files": len(keys), "problems": problems}, indent=1))
    sys.exit(any(p[1] == "bad checksum" for p in problems))
