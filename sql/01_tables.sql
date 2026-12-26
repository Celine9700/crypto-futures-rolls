-- Normalise raw rows. Every table carries an event time (when it happened)
-- and a known_at time (the first moment a trader could have seen it).
-- All timestamps are UTC.

-- Archive files mix milliseconds and, for spot from 2025, microseconds.
CREATE OR REPLACE MACRO to_utc(raw) AS
  make_timestamp(CASE WHEN raw > 100000000000000 THEN raw ELSE raw * 1000 END);

CREATE OR REPLACE TABLE contracts AS
WITH listed AS (
  SELECT series, min(to_utc(raw_time)) AS first_seen
  FROM raw_bars WHERE kind = 'dated' GROUP BY series
)
SELECT series,
       split_part(series, ':', 1)                                   AS venue,
       regexp_extract(series, ':([A-Z]+)USD', 1)                    AS coin,
       CASE WHEN series LIKE 'cm:%' THEN 'cm' ELSE 'um' END = 'cm'  AS inverse,
       strptime(right(series, 6), '%y%m%d') + INTERVAL 8 HOUR       AS expiry,
       -- USD face per coin-margined contract; coins per USDT-margined unit.
       CASE WHEN series LIKE 'cm:BTC%' THEN 100 WHEN series LIKE 'cm:%' THEN 10 ELSE 1 END AS multiplier,
       first_seen,
       first_seen + INTERVAL 1 HOUR                                 AS known_at
FROM listed;

-- One row per series and hour. Exact duplicates collapse; bars printed at or
-- after expiry are placeholders in the archive, so they are dropped.
CREATE OR REPLACE TABLE bars AS
SELECT r.series, r.kind, to_utc(r.raw_time) AS event_time,
       to_utc(r.raw_time) + INTERVAL 1 HOUR AS known_at,
       any_value(r.open) AS open, any_value(r.high) AS high, any_value(r.low) AS low,
       any_value(r.close) AS close, any_value(r.volume) AS volume, any_value(r.quote_volume) AS quote_volume
FROM raw_bars r LEFT JOIN contracts c USING (series)
WHERE c.expiry IS NULL OR to_utc(r.raw_time) < c.expiry
GROUP BY ALL;

CREATE OR REPLACE TABLE funding AS
SELECT DISTINCT series, date_trunc('hour', to_utc(raw_time)) AS event_time,
       date_trunc('hour', to_utc(raw_time)) AS known_at, rate
FROM raw_funding;

-- Delivery price: average index over the last 30 minutes. Binance samples
-- every second; each minute here counts as the middle of its open and close.
-- The 60-minute average and the last bar close are kept for comparison only.
CREATE OR REPLACE TABLE settlement AS
SELECT c.series, c.expiry AS event_time, c.expiry AS known_at,
       avg((m.open + m.close) / 2) FILTER (WHERE to_utc(m.raw_time) >= c.expiry - INTERVAL 30 MINUTE) AS price,
       count(*)     FILTER (WHERE to_utc(m.raw_time) >= c.expiry - INTERVAL 30 MINUTE) AS minutes,
       avg((m.open + m.close) / 2) AS price_60m,
       arg_max(m.close, m.raw_time) AS last_index,
       (SELECT arg_max(b.close, b.event_time) FROM bars b WHERE b.series = c.series) AS last_trade
FROM contracts c
JOIN raw_index_1m m
  ON m.series = c.venue || ':' || c.coin || CASE WHEN c.inverse THEN 'USD' ELSE 'USDT' END
 AND to_utc(m.raw_time) >= c.expiry - INTERVAL 60 MINUTE AND to_utc(m.raw_time) < c.expiry
GROUP BY c.series, c.expiry;
