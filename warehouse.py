"""Load the downloaded files into DuckDB and run the SQL in sql/.

cutoff limits what is loaded, so the development warehouse cannot contain a
single test-period price.
"""
import datetime as dt
import io
import json
import zipfile
from pathlib import Path

import duckdb
import polars as pl

ROOT = Path(__file__).parent
RAW = ROOT / "data" / "raw"
BAR_COLUMNS = ["raw_time", "open", "high", "low", "close", "volume", "close_time", "quote_volume"]
BAR_SCHEMA = {"series": pl.String, "kind": pl.String, "raw_time": pl.Int64, "open": pl.Float64, "high": pl.Float64,
              "low": pl.Float64, "close": pl.Float64, "volume": pl.Float64, "quote_volume": pl.Float64}


def read_zip(path):
    """Read one archive CSV. Some files have a header row and some do not."""
    with zipfile.ZipFile(path) as z:
        body = z.read(z.namelist()[0])
    header = body[:1].isalpha()
    return pl.read_csv(io.BytesIO(body), has_header=False, skip_rows=int(header), infer_schema_length=0)


def read_bars(path):
    t = read_zip(path)
    t = t.select(t.columns[:8]).rename(dict(zip(t.columns[:8], BAR_COLUMNS))).drop("close_time")
    return t.with_columns(pl.col("raw_time").cast(pl.Int64), pl.exclude("raw_time").cast(pl.Float64))


def series_name(path):
    """Turn an archive path into a series name such as um:BTCUSDT_241227 or cm:BTCUSD:perp."""
    parts = path.relative_to(RAW).parts
    if parts[0] == "spot":
        return "um:" + parts[3] + ":spot", "spot"
    venue, kind, symbol = parts[1], parts[3], parts[4]
    if kind == "indexPriceKlines":
        return f"{venue}:{symbol}:index", "index"
    if symbol[-6:].isdigit():
        return f"{venue}:{symbol}", "dated"
    return f"{venue}:{symbol.removesuffix('_PERP')}:perp", "perp"


def stage(cutoff):
    """Write parquet staging files with rows strictly before cutoff (a UTC date)."""
    out = ROOT / "data" / f"stage_{cutoff}"
    out.mkdir(parents=True, exist_ok=True)
    files = sorted(RAW.rglob("*.zip"))
    note = out / "files.txt"
    if note.exists() and note.read_text() == str(len(files)):
        return out
    limit = int(dt.datetime.combine(cutoff, dt.time(), dt.timezone.utc).timestamp() * 1000)
    ms = pl.when(pl.col("raw_time") > 10**14).then(pl.col("raw_time") // 1000).otherwise(pl.col("raw_time"))
    groups = {}
    for p in files:
        if "fundingRate" not in p.parts:
            groups.setdefault((*series_name(p), "1m" in p.parts), []).append(p)
    hourly, minute = [], []
    for (series, kind, is_minute), paths in groups.items():
        t = pl.concat([read_bars(p) for p in paths]).filter(ms < limit)
        t = t.select(pl.lit(series).alias("series"), pl.lit(kind).alias("kind"), pl.all())
        if is_minute:
            t = t.with_columns(pl.lit(series.removesuffix(":index")).alias("series"))
        if len(t):
            (minute if is_minute else hourly).append(t)
    pl.concat(hourly).write_parquet(out / "bars.parquet")
    pl.concat(minute).write_parquet(out / "index_1m.parquet")
    rows = []
    for p in sorted(RAW.glob("futures/um/monthly/fundingRate/*/*.zip")):
        t = read_zip(p)
        rows.append(t.select(pl.lit(f"um:{p.parent.name}:perp").alias("series"), pl.col(t.columns[0]).cast(pl.Int64).alias("raw_time"),
                             pl.col(t.columns[2]).cast(pl.Float64).alias("rate")))
    for p in sorted((ROOT / "data" / "api").glob("funding_*.json")):
        j = [x for x in json.loads(p.read_text()) if x["fundingTime"] < limit]
        if j:
            name = "cm:" + p.stem.removeprefix("funding_").removesuffix("_PERP") + ":perp"
            rows.append(pl.DataFrame({"series": [name] * len(j), "raw_time": [x["fundingTime"] for x in j],
                                      "rate": [float(x["fundingRate"]) for x in j]}))
    pl.concat(rows).filter(ms < limit).write_parquet(out / "funding.parquet")
    note.write_text(str(len(files)))
    return out


def build(folder, first_day, last_day):
    """Build every table from staged parquet files and return the connection."""
    con = duckdb.connect()
    con.execute("SET memory_limit='600MB'; SET threads=2")
    # DuckDB guesses the generated day list has one row and picks a loop join that runs for minutes.
    con.execute("SET asof_loop_join_threshold=0")
    con.execute(f"SET temp_directory='{(ROOT / 'data' / 'tmp').as_posix()}'")
    folder = Path(folder).as_posix()
    con.execute(f"CREATE VIEW raw_bars AS SELECT * FROM read_parquet('{folder}/bars.parquet')")
    con.execute(f"CREATE VIEW raw_index_1m AS SELECT * FROM read_parquet('{folder}/index_1m.parquet')")
    con.execute(f"CREATE VIEW raw_funding AS SELECT * FROM read_parquet('{folder}/funding.parquet')")
    con.execute(f"SET VARIABLE first_day = '{first_day}'; SET VARIABLE last_day = '{last_day}'")
    for name in ("01_tables", "02_asof", "04_panel", "03_quality", "05_continuous"):
        con.execute((ROOT / "sql" / f"{name}.sql").read_text())
    return con


def frame(con, query):
    """Query result as a polars frame without needing pyarrow."""
    cur = con.execute(query)
    names = [d[0] for d in cur.description]
    return pl.DataFrame(cur.fetchall(), schema=names, orient="row", infer_schema_length=None)
