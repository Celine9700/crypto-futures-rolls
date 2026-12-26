-- Normalise raw rows. Every table carries an event time (when it happened)
-- and a known_at time (the first moment a trader could have seen it).
-- All timestamps are UTC.

-- Archive files mix milliseconds and, for spot from 2025, microseconds.
CREATE OR REPLACE MACRO to_utc(raw) AS
  make_timestamp(CASE WHEN raw > 100000000000000 THEN raw ELSE raw * 1000 END);

CREATE OR REPLACE TABLE contracts AS
WITH listed AS (
  SELECT series, min(to_utc(raw_time)) AS first_seen, max(to_utc(raw_time)) FILTER (WHERE volume > 0) AS last_trade_hour
  FROM raw_bars WHERE kind = 'dated' GROUP BY series),
named AS (
  SELECT series,
         split_part(series, ':', 1)                             AS venue,
         regexp_extract(series, ':([A-Z]+)USD', 1)              AS coin,
         series LIKE 'cm:%'                                     AS inverse,
         strptime(right(series, 6), '%y%m%d') + INTERVAL 8 HOUR AS expiry,
         -- USD face per coin-margined contract; coins per USDT-margined unit.
         CASE WHEN series LIKE 'cm:BTC%' THEN 100 WHEN series LIKE 'cm:%' THEN 10 ELSE 1 END AS multiplier,
         first_seen,
         first_seen + INTERVAL 1 HOUR                           AS known_at,
         last_trade_hour,
         (SELECT max(to_utc(raw_time)) FROM raw_bars)           AS data_end
  FROM listed)
-- stopped_at: the exchange closed some contracts long before their stated
-- expiry. After that the archive only repeats the last price, so the position
-- must be settled then. No rule may read this column.
SELECT * EXCLUDE (last_trade_hour, data_end),
       CASE WHEN last_trade_hour < least(expiry, data_end) - INTERVAL 7 DAY THEN last_trade_hour + INTERVAL 1 HOUR END AS stopped_at
FROM named;

-- One row per series and hour. Exact duplicates collapse; bars printed at or
-- after expiry are placeholders in the archive, so they are dropped.
CREATE OR REPLACE TABLE bars AS
SELECT r.series, r.kind, to_utc(r.raw_time) AS event_time,
       to_utc(r.raw_time) + INTERVAL 1 HOUR AS known_at,
       any_value(r.open) AS open, any_value(r.high) AS high, any_value(r.low) AS low,
       any_value(r.close) AS close, any_value(r.volume) AS volume, any_value(r.quote_volume) AS quote_volume
FROM raw_bars r LEFT JOIN contracts c USING (series)
WHERE c.expiry IS NULL OR to_utc(r.raw_time) < coalesce(c.stopped_at, c.expiry)
GROUP BY ALL;

CREATE OR REPLACE TABLE funding AS
SELECT DISTINCT series, date_trunc('hour', to_utc(raw_time)) AS event_time,
       date_trunc('hour', to_utc(raw_time)) AS known_at, rate
FROM raw_funding;

-- Delivery price: average index over the last hour before 08:00 UTC, and over
-- the last 30 minutes for expiries from 11 November 2024, when Binance changed
-- the rule. Binance samples every second; here each minute counts as the middle
-- of its open and close. The other columns are kept for comparison only.
CREATE OR REPLACE TABLE settlement AS
SELECT series, event_time, event_time AS known_at,
       CASE WHEN event_time >= TIMESTAMP '2024-11-11' THEN price_30m ELSE price_60m END AS price,
       * EXCLUDE (series, event_time)
FROM (
  SELECT c.series, c.expiry AS event_time,
         avg((m.open + m.close) / 2) FILTER (WHERE to_utc(m.raw_time) >= c.expiry - INTERVAL 30 MINUTE) AS price_30m,
         avg((m.open + m.close) / 2) AS price_60m,
         count(*) AS minutes,
         arg_max(m.close, m.raw_time) AS last_index,
         (SELECT arg_max(b.close, b.event_time) FROM bars b WHERE b.series = c.series) AS last_trade
  FROM contracts c
  JOIN raw_index_1m m
    ON m.series = c.venue || ':' || c.coin || CASE WHEN c.inverse THEN 'USD' ELSE 'USDT' END
   AND to_utc(m.raw_time) >= c.expiry - INTERVAL 60 MINUTE AND to_utc(m.raw_time) < c.expiry
  WHERE c.stopped_at IS NULL
  GROUP BY c.series, c.expiry)
UNION ALL BY NAME
-- Early stops settle at the index in the last hour that traded.
SELECT c.series, c.stopped_at AS event_time, c.stopped_at AS known_at, (i.open + i.close) / 2 AS price, 60 AS minutes, i.close AS last_index,
       (SELECT arg_max(b.close, b.event_time) FROM bars b WHERE b.series = c.series) AS last_trade
FROM contracts c JOIN bars i ON i.series = c.venue || ':' || c.coin || CASE WHEN c.inverse THEN 'USD:index' ELSE 'USDT:spot' END
 AND i.event_time = c.stopped_at - INTERVAL 1 HOUR
WHERE c.stopped_at IS NOT NULL;
