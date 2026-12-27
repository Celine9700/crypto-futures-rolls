"""python run.py develop | test. Reads downloaded files, writes reports/*.json."""
import argparse
import datetime as dt
import json
import sys

import numpy as np

import pairs
import predict
import stats
import study
from warehouse import ROOT, build, frame, stage

P = study.PROTOCOL
DAY = dt.date.fromisoformat
NAMES = ("fixed", "settle", "volume", "carry", "perp")


def quality(con):
    rows = frame(con, """SELECT check_name, CASE WHEN series LIKE '%:spot' THEN 'spot' WHEN series LIKE '%:index' THEN 'index'
                                WHEN series LIKE '%:perp' THEN 'perpetual' ELSE left(series, 2) || ' dated' END AS kind,
                                count(*) AS series, sum(n)::BIGINT AS rows, count(*) FILTER (WHERE n > 0) AS series_affected
                         FROM quality GROUP BY ALL ORDER BY ALL""")
    alarm = con.execute("SELECT venue || ':' || coin || ' ' || strftime(expiry, '%Y-%m-%d') FROM missing_contracts ORDER BY 1").fetchall()
    thin = con.execute("SELECT venue || ':' || coin, count(*), min(day)::DATE::VARCHAR, max(day)::DATE::VARCHAR FROM thin_curve_days GROUP BY 1 ORDER BY 1").fetchall()
    bars = con.execute("SELECT count(*) FROM bars").fetchone()[0]
    return {"bars": bars, "contracts": con.execute("SELECT count(*) FROM contracts").fetchone()[0], "checks": rows.to_dicts(),
            "missing_contracts": [a[0] for a in alarm], "days_with_one_contract": [list(t) for t in thin]}


def settlements(con, first, last):
    """Compare the approximation with published prices and with naive alternatives."""
    rows = frame(con, f"SELECT * FROM settlement WHERE event_time::DATE BETWEEN '{first}' AND '{last}' ORDER BY series").to_dicts()
    out = []
    for r in rows:
        pair = r["series"].split(":")[1].rsplit("_", 1)[0]
        published = json.loads((ROOT / "data" / "api" / f"delivery_{pair}.json").read_text())
        day = r["event_time"].date()
        hit = [x["deliveryPrice"] for x in published if dt.datetime.fromtimestamp(x["deliveryTime"] / 1000, dt.timezone.utc).date() == day]
        if hit:
            gap = {k: abs(r[k] / hit[0] - 1) * 1e4 for k in ("price", "price_30m", "price_60m", "last_index", "last_trade")}
            out.append({"series": r["series"], "official": hit[0], **gap})
    summary = {k: {"median_bps": float(np.median([o[k] for o in out])), "max_bps": float(max(o[k] for o in out))}
               for k in ("price", "price_30m", "price_60m", "last_index", "last_trade")} if out else {}
    return {"settled_contracts": len(rows), "with_published_price": len(out), "absolute_gap": summary, "rows": out}


def grid(data, first, last):
    """Net return of every candidate setting on the development period."""
    costs, table = study.make_costs(), {"fixed": {}, "carry": {}}
    g = P["development_grid"]
    for n in g["roll_days"]:
        r = study.run(data, "um", "fixed", costs, {"roll_days": n}, first, last)
        table["fixed"][str(n)] = np.mean(list(study.average(r).values())) * 36500
    for h in g["horizon"]:
        for m in g["multiple"]:
            r = study.run(data, "um", "carry", costs, {"horizon": h, "multiple": m}, first, last)
            table["carry"][f"{h}/{m}"] = np.mean(list(study.average(r).values())) * 36500
    return table


def compare_all(data, choice, first, last, blocks):
    out = {"strategies": {}, "secondary": [], "sensitivity": {}}
    costs = study.make_costs()
    done = {(v, n): study.run(data, v, n, costs, choice, first, last) for v in ("um", "cm") for n in NAMES}
    for (v, n), r in done.items():
        out["strategies"][f"{v}:{n}"] = study.summarise(r, v == "um") | {"by_coin_pct_per_year": {c: float(np.mean([b["ret"] for b in book]) * 36500) for c, (book, _) in r.items()}}
    primary = study.compare(done["um", "carry"], done["um", "fixed"])
    primary["other_blocks"] = {str(b): study.compare(done["um", "carry"], done["um", "fixed"], b) for b in blocks}
    primary["by_coin"] = {c: study.compare({c: done["um", "carry"][c]}, {c: done["um", "fixed"][c]}) for c in ("BTC", "ETH")}
    out["primary"] = primary
    for v, a, b in P["secondary"]:
        if b == "cash":
            r = study.average(done[v, a])
            bill = study.bill_returns(list(r))
            t = stats.mean_test([(r[d] - bill[d]) * 100 for d in r])
        else:
            t = study.compare(done[v, a], done[v, b])
        out["secondary"].append({"name": f"{v}: {a} minus {b}", **t})
    for r, p in zip(out["secondary"], stats.holm([r["p"] for r in out["secondary"]])):
        r["holm_p"] = p
    for name in P["costs"]["scenarios"]:
        c = study.make_costs(name)
        a, b, k = (study.run(data, "um", n, c, choice, first, last) for n in ("carry", "fixed", "perp"))
        out["sensitivity"][name] = {"carry": np.mean(list(study.average(a).values())) * 36500, "fixed": np.mean(list(study.average(b).values())) * 36500,
                                    "perp": np.mean(list(study.average(k).values())) * 36500, "carry_minus_fixed": study.compare(a, b)}
    return out, done


def curves(con, data, done, choice, first, last):
    """Basis income against funding, contract by contract, and what a stitched series would have claimed."""
    out = {"contracts": {}, "decomposition": {}, "stitched": {}, "curve_shape": {}}
    costs = study.make_costs()
    for coin in ("BTC", "ETH"):
        rows = study.decompose(data, "um", coin, costs, choice, first, last)
        years = len(rows) / 365
        out["decomposition"][coin] = {k: float(sum(r[k] for r in rows) / years * 100) for k in ("basis_income", "time", "yield_change", "funding")}
        out["contracts"][coin] = study.by_contract(rows)
        c = frame(con, f"SELECT * FROM continuous('um', '{coin}', {choice['roll_days']}) WHERE day::DATE BETWEEN '{first}' AND '{last}'")
        gaps = c.filter("rolled")
        out["stitched"][coin] = {"rolls": len(gaps), "sum_of_gaps_usd": float(gaps["gap"].sum()),
                                 "sum_of_log_gaps_pct": float((np.log(gaps["unadjusted"]) - np.log(gaps["unadjusted"] - gaps["gap"])).sum() * 100)}
        s = frame(con, f"""SELECT avg((info_basis > 0)::INT) AS share_above_spot, avg(info_basis / days_to_expiry * 36500) AS mean_yield_pct,
                                  quantile_cont(info_basis / days_to_expiry * 36500, [0.05, 0.5, 0.95]) AS q
                           FROM panel WHERE venue='um' AND coin='{coin}' AND NOT is_expiry AND days_to_expiry >= 7 AND day::DATE BETWEEN '{first}' AND '{last}'""").to_dicts()[0]
        out["curve_shape"][coin] = s
    book, trades = done["um", "fixed"]["BTC"]
    rolls = [t["day"] for t in trades if t["action"] == "buy back"]
    out["roll_ledger"] = study.ledger(book, trades, rolls[len(rolls) // 2]) if rolls else None
    return out


def main():
    mode = argparse.ArgumentParser()
    mode.add_argument("mode", choices=["develop", "test"])
    mode = mode.parse_args().mode
    d = P["dates"]
    first, last = (DAY(d["development_first"]), DAY(d["development_last"])) if mode == "develop" else (DAY(d["test_first"]), DAY(d["test_last"]))
    target = ROOT / "reports" / f"{mode}.json"
    if mode == "test":
        if P["status"] != "frozen":
            sys.exit("protocol.json is not frozen")
        if target.exists():
            sys.exit("the test period was already opened: reports/test.json exists")
    folder = stage(last + dt.timedelta(days=1))
    con = build(folder, d["development_first"], str(last))
    data = study.load_days(con)
    report = {"mode": mode, "first": str(first), "last": str(last), "quality": quality(con), "settlement": settlements(con, first, last)}
    choice = P.get("choice")
    if mode == "develop":
        report["grid_pct_per_year"] = table = grid(data, first, last)
        n = max(table["fixed"], key=table["fixed"].get)
        h, m = max(table["carry"], key=table["carry"].get).split("/")
        choice = report["choice"] = {"roll_days": int(n), "horizon": int(h), "multiple": int(m)}
    report["results"], done = compare_all(data, choice, first, last, P["statistics"]["block_checks"])
    report["curves"] = curves(con, data, done, choice, first, last)
    if mode == "develop":
        # Two USDT-margined contracts trade side by side only from late 2023, so the
        # size of a detectable gap is judged on those days, not on the years without a choice.
        choice_start = DAY(P["power_from"])
        a, b = study.average(done["um", "carry"]), study.average(done["um", "fixed"])
        t = stats.mean_test([(a[k] - b[k]) * 100 for k in a if k.date() >= choice_start])
        days = (DAY(d["test_last"]) - DAY(d["test_first"])).days + 1
        report["power"] = {"from": str(choice_start), "mean": t["mean"], "low": t["low"], "high": t["high"], "n": t["n"], "test_days": days, "detectable_pct_per_year": stats.detectable(t["se"] / 365 * np.sqrt(t["n"]), days)}
    rows = []
    for coin in ("BTC", "ETH"):
        rows += predict.study(study.live(data["um", coin], None, last), coin, score_from=first if mode == "test" else None)
    report["prediction"] = predict.adjust(rows)
    cost = P["costs"]["futures_fee"] + 1e-4
    moment = dt.datetime.combine(first, dt.time())
    report["pairs"] = pairs.study(con, "um", ("BTC", "ETH"), cost, moment, dt.datetime.combine(last, dt.time(23)))
    daily = {f"{v}:{n}": {str(k.date()): round(x, 9) for k, x in study.average(r).items()} for (v, n), r in done.items()}
    (ROOT / "reports" / f"{mode}_daily.json").write_text(json.dumps(daily))
    target.write_text(json.dumps(report, indent=1, default=str))
    print(json.dumps({k: report["results"][k] for k in ("primary", "secondary")}, indent=1))


if __name__ == "__main__":
    main()
