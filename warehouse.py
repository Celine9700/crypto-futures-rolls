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
    """Turn an archive path into a series name such as um:BTCUSDT_210625 or cm:BTCUSD:perp."""
    parts = path.relative_to(RAW).parts
    if parts[0] == "spot":
        return "um:" + parts[3] + ":spot", "spot"
    venue, kind, symbol = parts[1], parts[3], parts[4]
    if kind == "indexPriceKlines":
        return f"{venue}:{symbol}:index", "index"
    if symbol[-6:].isdigit():
        return f"{venue}:{symbol}", "dated"
    return f"{venue}:{symbol.removesuffix('_PERP')}:perp", "perp"
