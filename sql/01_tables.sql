-- Normalise raw rows. Every table carries an event time (when it happened)
-- and a known_at time (the first moment a trader could have seen it).
-- All timestamps are UTC.

CREATE OR REPLACE MACRO to_utc(raw) AS make_timestamp(raw * 1000);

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
