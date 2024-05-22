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
SELECT 'bad_timestamp', series, count(*) FILTER (WHERE to_utc(raw_time) NOT BETWEEN TIMESTAMP '2020-01-01' AND current_date + INTERVAL 1 DAY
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
