-- Data-quality checks. One row per finding type and series.
CREATE OR REPLACE TABLE quality AS
-- Hours absent between a series' first and last bar.
SELECT 'missing_bars' AS check_name, series,
       date_diff('hour', min(event_time), max(event_time)) + 1 - count(*) AS n
FROM bars GROUP BY series
UNION ALL
-- Hours in which nothing traded (index prices have no volume).
SELECT 'zero_volume', series, count(*) FILTER (WHERE volume = 0)
FROM bars WHERE kind <> 'index' GROUP BY series
UNION ALL
-- Hours inside a run of 24 or more bars with one unchanged close.
SELECT 'stale_price', series, coalesce(sum(len) FILTER (WHERE len >= 24), 0) FROM (
  SELECT series, run, count(*) AS len FROM (
    SELECT series, sum(moved) OVER (PARTITION BY series ORDER BY event_time) AS run FROM (
      SELECT series, event_time,
             CASE WHEN close = lag(close) OVER (PARTITION BY series ORDER BY event_time) THEN 0 ELSE 1 END AS moved
      FROM bars)) GROUP BY series, run) GROUP BY series
UNION ALL
SELECT 'duplicate_rows', series, count(*) - count(DISTINCT raw_time) FROM raw_bars GROUP BY series
UNION ALL
-- Same hour, different prices: a real conflict that nothing should hide.
SELECT 'conflicting_rows', series, count(*) - count(DISTINCT event_time) FROM bars GROUP BY series
UNION ALL
SELECT 'microsecond_rows', series, count(*) FILTER (WHERE raw_time > 100000000000000) FROM raw_bars GROUP BY series
UNION ALL
SELECT 'bad_timestamp', series, count(*) FILTER (WHERE to_utc(raw_time) NOT BETWEEN TIMESTAMP '2020-01-01' AND TIMESTAMP '2027-01-01'
       OR minute(to_utc(raw_time)) <> 0) FROM raw_bars GROUP BY series
UNION ALL
SELECT 'bars_after_expiry', r.series, count(*) FROM raw_bars r JOIN contracts c USING (series)
WHERE to_utc(r.raw_time) >= c.expiry GROUP BY r.series
UNION ALL
SELECT 'stopped_early', series, count(stopped_at) FROM contracts GROUP BY series
UNION ALL
SELECT 'bad_ohlc', series, count(*) FILTER (WHERE NOT (low <= least(open, close) AND high >= greatest(open, close) AND low > 0))
FROM bars GROUP BY series
UNION ALL
SELECT 'settlement_minutes_missing', series, 60 - minutes FROM settlement;

-- Missing-contract alarm. The expected calendar is worked out from the rule
-- (last Friday of March, June, September and December), not from the files, so
-- a quarter missing for every coin still raises it.
CREATE OR REPLACE VIEW missing_contracts AS
WITH span AS (SELECT venue, coin, min(expiry) AS a, max(expiry) AS b FROM contracts GROUP BY ALL),
     quarters AS (SELECT unnest(generate_series(DATE '2020-03-01', DATE '2027-12-01', INTERVAL 3 MONTH)) AS m),
     dates AS (SELECT last_day(m) - CAST((isodow(last_day(m)) + 2) % 7 AS INTEGER) + INTERVAL 8 HOUR AS expiry FROM quarters)
SELECT s.venue, s.coin, d.expiry FROM span s JOIN dates d ON d.expiry BETWEEN s.a AND s.b
ANTI JOIN contracts c ON c.venue = s.venue AND c.coin = s.coin AND c.expiry = d.expiry
ORDER BY ALL;

-- Second alarm: days on which a coin had fewer than two visible contracts.
CREATE OR REPLACE VIEW thin_curve_days AS
SELECT venue, coin, day, count(DISTINCT series) AS visible FROM panel
WHERE NOT is_expiry GROUP BY ALL HAVING count(DISTINCT series) < 2;
