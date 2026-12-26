-- One row per day and visible contract. A "day" ends at 08:00 UTC, which is
-- also the expiry time. Columns named info_* use only bars known by 07:00.
-- Orders fill at 08:00, one hour after the information was fixed.
CREATE OR REPLACE TEMP TABLE reference_prices AS
SELECT series AS reference, event_time, close FROM bars WHERE kind IN ('spot', 'index');

-- Hourly basis, stamped with the one decision day whose 24-hour window holds it:
-- bars known after 07:00 yesterday and by 07:00 today belong to today at 08:00.
CREATE OR REPLACE TEMP TABLE hourly_basis AS
SELECT f.series, f.known_at, f.volume, ln(f.close / r.close) AS log_basis,
       CASE WHEN c.inverse THEN f.volume * c.multiplier ELSE f.quote_volume END AS dollars,
       date_trunc('day', f.known_at - INTERVAL 8 HOUR) + INTERVAL 32 HOUR AS day
FROM bars f JOIN (SELECT *, venue || ':' || coin || CASE WHEN inverse THEN 'USD:index' ELSE 'USDT:spot' END AS reference FROM contracts) c USING (series)
JOIN reference_prices r ON r.reference = c.reference AND r.event_time = f.event_time;

CREATE OR REPLACE TABLE panel AS
WITH days AS (
  SELECT unnest(generate_series(CAST(getvariable('first_day') AS TIMESTAMP) + INTERVAL 8 HOUR,
                                CAST(getvariable('last_day') AS TIMESTAMP) + INTERVAL 8 HOUR, INTERVAL 1 DAY)) AS day),
visible AS (
  SELECT d.day, c.*, c.last_day = d.day AS is_expiry
  FROM days d JOIN (
    -- An early stop is settled at the first 08:00 after it.
    SELECT *, CASE WHEN stopped_at IS NULL THEN expiry
                   ELSE date_trunc('day', stopped_at - INTERVAL 8 HOUR - INTERVAL 1 MICROSECOND) + INTERVAL 32 HOUR END AS last_day FROM contracts) c ON c.known_at <= d.day - INTERVAL 1 HOUR AND c.last_day >= d.day),
info AS (
  SELECT day, series, avg(log_basis) FILTER (WHERE volume > 0) AS info_basis, sum(dollars) AS info_volume
  FROM hourly_basis GROUP BY day, series),
priced AS (
  SELECT v.*, m.close AS last_price, m.event_time = v.day - INTERVAL 1 HOUR AND m.volume > 0 AS traded
  FROM visible v ASOF LEFT JOIN bars m ON m.series = v.series AND v.day >= m.known_at)
SELECT p.day, p.venue, p.coin, p.series, p.inverse, p.multiplier, p.expiry, p.is_expiry,
       date_diff('hour', p.day, p.expiry) / 24.0 AS days_to_expiry,
       i.info_basis, coalesce(i.info_volume, 0) AS info_volume,
       CASE WHEN p.is_expiry THEN s.price ELSE p.last_price END AS price,
       coalesce(p.traded, false) AND NOT p.is_expiry AS can_trade
FROM priced p LEFT JOIN info i USING (day, series) LEFT JOIN settlement s ON s.series = p.series
ORDER BY p.venue, p.coin, p.day, p.expiry;

-- Prices of the coin itself and of the perpetual, plus funding paid since the last day.
CREATE OR REPLACE TABLE reference AS
WITH days AS (
  SELECT unnest(generate_series(CAST(getvariable('first_day') AS TIMESTAMP) + INTERVAL 8 HOUR,
                                CAST(getvariable('last_day') AS TIMESTAMP) + INTERVAL 8 HOUR, INTERVAL 1 DAY)) AS day),
keys AS (SELECT DISTINCT venue, coin, inverse FROM contracts),
grid AS (
  SELECT d.day, k.*, venue || ':' || coin || CASE WHEN inverse THEN 'USD:index' ELSE 'USDT:spot' END AS spot_series,
         venue || ':' || coin || CASE WHEN inverse THEN 'USD:perp' ELSE 'USDT:perp' END AS perp_series
  FROM days d CROSS JOIN keys k),
paid AS (
  SELECT f.series, f.event_time, f.rate, b.close AS price
  FROM funding f ASOF LEFT JOIN bars b ON b.series = f.series AND f.event_time >= b.known_at),
fund AS (
  SELECT g.day, g.perp_series, sum(p.rate * p.price) AS funding_linear, sum(p.rate / p.price) AS funding_inverse,
         sum(p.rate) AS funding_rate, count(*) AS funding_events
  FROM grid g JOIN paid p ON p.series = g.perp_series AND p.event_time > g.day - INTERVAL 1 DAY AND p.event_time <= g.day
  GROUP BY ALL),
s AS (SELECT g.*, b.close AS spot, b.event_time = g.day - INTERVAL 1 HOUR AS spot_fresh
      FROM grid g ASOF LEFT JOIN bars b ON b.series = g.spot_series AND g.day >= b.known_at)
SELECT s.day, s.venue, s.coin, s.inverse, s.spot, coalesce(s.spot_fresh, false) AS spot_fresh,
       b.close AS perp, coalesce(b.event_time = s.day - INTERVAL 1 HOUR AND b.volume > 0, false) AS perp_can_trade,
       coalesce(f.funding_linear, 0) AS funding_linear, coalesce(f.funding_inverse, 0) AS funding_inverse,
       coalesce(f.funding_rate, 0) AS funding_rate, coalesce(f.funding_events, 0) AS funding_events
FROM s ASOF LEFT JOIN bars b ON b.series = s.perp_series AND s.day >= b.known_at
LEFT JOIN fund f ON f.day = s.day AND f.perp_series = s.perp_series
ORDER BY s.venue, s.coin, s.day;
