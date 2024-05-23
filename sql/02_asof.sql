-- Point-in-time views. Each takes a moment and returns only what was visible then.

CREATE OR REPLACE MACRO contracts_asof(ts) AS TABLE
  SELECT * EXCLUDE (stopped_at) FROM contracts WHERE known_at <= ts AND expiry > ts AND (stopped_at IS NULL OR stopped_at > ts);

CREATE OR REPLACE MACRO bars_asof(ts) AS TABLE
  SELECT * FROM bars WHERE known_at <= ts;

CREATE OR REPLACE MACRO curve_asof(ts) AS TABLE
  SELECT c.venue, c.coin, c.series, c.expiry,
         date_diff('minute', ts, c.expiry) / 1440.0 AS days_to_expiry,
         arg_max(b.close, b.event_time) AS last_close, max(b.known_at) AS price_known_at
  FROM contracts_asof(ts) c JOIN bars_asof(ts) b USING (series)
  GROUP BY ALL ORDER BY venue, coin, expiry;
