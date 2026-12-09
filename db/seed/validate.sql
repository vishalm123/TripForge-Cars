-- Data validation for tripforge_cars.
-- Run after seeding AND after load tests (it checks invariants the API must preserve).
--   docker compose -f docker-compose.dev.yml exec -T postgres \
--     psql -U cars_svc -d tripforge_cars -f /db/seed/validate.sql
-- Any failed check raises an exception -> psql exits non-zero (usable in CI).

\set ON_ERROR_STOP on

DO $$
DECLARE
    n BIGINT;
    missing TEXT;
BEGIN
    -- 1. Reference data and inventory present
    SELECT count(*) INTO n FROM locations;
    IF n <> 5 THEN RAISE EXCEPTION 'FAIL: expected 5 locations, found %', n; END IF;
    SELECT count(*) INTO n FROM cars;
    IF n = 0 THEN RAISE EXCEPTION 'FAIL: cars table is empty'; END IF;

    -- 2. The double-booking guard still exists. If someone drops it in a later
    --    migration, check 3 might still pass on seed data but the API would be unsafe.
    SELECT count(*) INTO n
    FROM pg_constraint
    WHERE conrelid = 'reservations'::regclass AND contype = 'x' AND conname = 'reservations_no_overlap';
    IF n <> 1 THEN RAISE EXCEPTION 'FAIL: exclusion constraint reservations_no_overlap is missing'; END IF;

    -- 3. No overlapping CONFIRMED reservations for the same car.
    --    This is the double-booking check used after Locust Experiment 4.
    SELECT count(*) INTO n
    FROM reservations a
    JOIN reservations b
      ON a.car_id = b.car_id
     AND a.reservation_id < b.reservation_id
     AND daterange(a.pickup_date, a.return_date, '[)') && daterange(b.pickup_date, b.return_date, '[)')
    WHERE a.status = 'CONFIRMED' AND b.status = 'CONFIRMED';
    IF n > 0 THEN RAISE EXCEPTION 'FAIL: % pairs of overlapping CONFIRMED reservations', n; END IF;

    -- 4. Price = days x daily price (prices are static in the MVP)
    SELECT count(*) INTO n
    FROM reservations r JOIN cars c USING (car_id)
    WHERE r.total_price_usd <> (r.return_date - r.pickup_date) * c.daily_price_usd;
    IF n > 0 THEN RAISE EXCEPTION 'FAIL: % reservations have total_price_usd <> days * daily_price_usd', n; END IF;

    -- 5. Reservations made before pickup
    SELECT count(*) INTO n FROM reservations WHERE created_at >= pickup_date::timestamptz;
    IF n > 0 THEN RAISE EXCEPTION 'FAIL: % reservations created on/after pickup day', n; END IF;

    -- 6. Seeded reservations stay inside the shared window (API-made ones must too)
    SELECT count(*) INTO n FROM reservations
    WHERE pickup_date < date '2027-03-01' OR return_date > date '2027-05-31';
    IF n > 0 THEN RAISE EXCEPTION 'FAIL: % reservations outside 2027-03-01..2027-05-31', n; END IF;

    -- 7. No confirmed reservation on an out-of-service car
    SELECT count(*) INTO n
    FROM reservations r JOIN cars c USING (car_id)
    WHERE r.status = 'CONFIRMED' AND NOT c.active;
    IF n > 0 THEN RAISE EXCEPTION 'FAIL: % CONFIRMED reservations on inactive cars', n; END IF;

    -- 8. Coverage: every (city, category) has at least one active car
    SELECT string_agg(l.city_code || '/' || cat, ', ') INTO missing
    FROM locations l
    CROSS JOIN unnest(ARRAY['ECONOMY','COMPACT','MIDSIZE','SUV','MINIVAN','LUXURY']) AS cat
    WHERE NOT EXISTS (SELECT 1 FROM cars c WHERE c.city_code = l.city_code AND c.category = cat AND c.active);
    IF missing IS NOT NULL THEN RAISE EXCEPTION 'FAIL: no active cars for %', missing; END IF;

    -- 9. Demo path: >= 10 active LAX cars free for a typical demo trip (2027-03-15 -> 2027-03-20).
    --    Same shape as the availability query the API will use (VIS-26).
    SELECT count(*) INTO n
    FROM cars c
    WHERE c.city_code = 'LAX' AND c.active
      AND NOT EXISTS (
          SELECT 1 FROM reservations r
          WHERE r.car_id = c.car_id AND r.status = 'CONFIRMED'
            AND daterange(r.pickup_date, r.return_date, '[)') && daterange(date '2027-03-15', date '2027-03-20', '[)'));
    IF n < 10 THEN RAISE EXCEPTION 'FAIL: only % LAX cars available 2027-03-15..2027-03-20 (need >= 10)', n; END IF;

    -- 10. Prices plausible: on average ECONOMY is cheaper than LUXURY in every city
    SELECT string_agg(city_code, ', ') INTO missing
    FROM (SELECT city_code,
                 avg(daily_price_usd) FILTER (WHERE category = 'ECONOMY') AS eco,
                 avg(daily_price_usd) FILTER (WHERE category = 'LUXURY')  AS lux
          FROM cars GROUP BY city_code) s
    WHERE eco >= lux;
    IF missing IS NOT NULL THEN RAISE EXCEPTION 'FAIL: ECONOMY not cheaper than LUXURY in %', missing; END IF;

    RAISE NOTICE 'All cars data checks passed.';
END
$$;

-- Summary (informational)
SELECT
    (SELECT count(*) FROM locations)                                  AS locations,
    (SELECT count(*) FROM companies)                                  AS companies,
    (SELECT count(*) FROM cars)                                       AS cars,
    (SELECT count(*) FROM cars WHERE NOT active)                      AS inactive_cars,
    (SELECT count(*) FROM cars WHERE city_code = 'LAX' AND active)    AS lax_active_cars,
    (SELECT count(*) FROM reservations)                               AS reservations,
    (SELECT count(*) FROM reservations WHERE status = 'CANCELLED')    AS cancelled,
    (SELECT min(daily_price_usd) FROM cars)                           AS min_daily,
    (SELECT max(daily_price_usd) FROM cars)                           AS max_daily,
    (SELECT min(pickup_date) FROM reservations)                       AS first_pickup,
    (SELECT max(return_date) FROM reservations)                       AS last_return;
