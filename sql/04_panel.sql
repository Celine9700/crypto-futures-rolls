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
  SELECT unnest(generate_series(TIMESTAMP '{first_day}' + INTERVAL 8 HOUR,
                                TIMESTAMP '{last_day}' + INTERVAL 8 HOUR, INTERVAL 1 DAY)) AS day),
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
