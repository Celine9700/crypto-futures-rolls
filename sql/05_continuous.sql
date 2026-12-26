-- Stitched series for a fixed roll N days before expiry. These are signals.
-- No profit is ever computed from them: on a roll day the unadjusted price
-- jumps by the gap between two contracts, and nobody earns that gap.
CREATE OR REPLACE MACRO continuous(v, k, roll_days) AS TABLE
WITH held AS (
  SELECT day, arg_min(series, expiry) AS series
  FROM panel WHERE venue = v AND coin = k AND days_to_expiry > roll_days AND price IS NOT NULL GROUP BY day),
priced AS (
  SELECT h.day, h.series, p.price, lag(h.series) OVER w AS old_series
  FROM held h JOIN panel p ON p.series = h.series AND p.day = h.day WINDOW w AS (ORDER BY h.day)),
gaps AS (
  SELECT n.day, n.series, n.price, n.old_series,
         coalesce(o.price, n.price) AS old_price
  FROM priced n LEFT JOIN panel o ON o.series = n.old_series AND o.day = n.day)
SELECT day, series, price AS unadjusted, series <> old_series AS rolled, price - old_price AS gap,
       price + coalesce(sum(price - old_price) OVER later, 0) AS difference_adjusted,
       price * coalesce(exp(sum(ln(price / old_price)) OVER later), 1) AS ratio_adjusted
FROM gaps WINDOW later AS (ORDER BY day ROWS BETWEEN 1 FOLLOWING AND UNBOUNDED FOLLOWING)
ORDER BY day;
