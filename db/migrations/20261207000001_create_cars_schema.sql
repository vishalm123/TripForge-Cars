-- migrate:up

-- btree_gist lets a GiST index handle plain "=" on TEXT (car_id), so one
-- exclusion constraint can combine "same car" (=) with "dates overlap" (&&).
-- It is a trusted extension (PG13+): the database owner may create it.
CREATE EXTENSION IF NOT EXISTS btree_gist;

-- Reference data -------------------------------------------------------------

CREATE TABLE locations (
    city_code    CHAR(3) PRIMARY KEY CHECK (city_code ~ '^[A-Z]{3}$'),  -- shared TripForge city code
    city_name    TEXT    NOT NULL UNIQUE,
    branch_name  TEXT    NOT NULL
);

CREATE TABLE companies (
    company_id  SMALLINT PRIMARY KEY CHECK (company_id > 0),
    name        TEXT     NOT NULL UNIQUE
);

-- Inventory: one row = one physical, bookable car -----------------------------

CREATE TABLE cars (
    car_id           TEXT          PRIMARY KEY CHECK (car_id ~ '^CAR-[0-9]+$'),
    company_id       SMALLINT      NOT NULL REFERENCES companies (company_id),
    city_code        CHAR(3)       NOT NULL REFERENCES locations (city_code),
    category         TEXT          NOT NULL
                                   CHECK (category IN ('ECONOMY', 'COMPACT', 'MIDSIZE', 'SUV', 'MINIVAN', 'LUXURY')),
    model            TEXT          NOT NULL CHECK (length(model) BETWEEN 1 AND 100),
    seats            SMALLINT      NOT NULL CHECK (seats BETWEEN 2 AND 9),
    transmission     TEXT          NOT NULL DEFAULT 'AUTOMATIC' CHECK (transmission IN ('AUTOMATIC', 'MANUAL')),
    daily_price_usd  NUME   RIC(10,2) NOT NULL CHECK (daily_price_usd > 0),
    active           BOOLEAN       NOT NULL DEFAULT TRUE,
    is_synthetic     BOOLEAN       NOT NULL DEFAULT TRUE CHECK (is_synthetic)
);

-- The main search: WHERE city_code = ? [AND category = ?]
CREATE INDEX cars_search_idx ON cars (city_code, category);

-- Simulated reservations ------------------------------------------------------

CREATE SEQUENCE reservation_number_seq START 100000;

CREATE TABLE reservations (
    reservation_id   TEXT          PRIMARY KEY DEFAULT ('RS-' || nextval('reservation_number_seq'))
                                   CHECK (reservation_id ~ '^RS-[0-9]+$'),
    car_id           TEXT          NOT NULL REFERENCES cars (car_id),
    pickup_date      DATE          NOT NULL,
    return_date      DATE          NOT NULL,   -- exclusive: the car is free again on this day
    driver_name      TEXT          NOT NULL CHECK (length(driver_name) BETWEEN 1 AND 100),
    total_price_usd  NUMERIC(10,2) NOT NULL CHECK (total_price_usd >= 0),
    status           TEXT          NOT NULL DEFAULT 'CONFIRMED' CHECK (status IN ('CONFIRMED', 'CANCELLED')),
    created_at       TIMESTAMPTZ   NOT NULL DEFAULT now(),
    is_synthetic     BOOLEAN       NOT NULL DEFAULT TRUE CHECK (is_synthetic),

    -- DATE - DATE = integer days. 1..30 days, same limit as the API.
    CONSTRAINT reservations_length_1_to_30_days CHECK (return_date - pickup_date BETWEEN 1 AND 30),

    -- The double-booking guard. Two CONFIRMED rows for the same car whose
    -- half-open ranges [pickup, return) overlap are rejected by the database,
    -- even when two transactions insert at the same moment.
    -- Error: SQLSTATE 23P01 (exclusion_violation) -> the API returns 409.
    -- '[)' means a return on the 10th and a new pickup on the 10th do NOT overlap.
    -- CANCELLED rows are ignored (partial constraint), so they never block a car.
    -- The GiST index behind this constraint also serves the availability query
    -- (NOT EXISTS an overlapping CONFIRMED reservation for this car).
    CONSTRAINT reservations_no_overlap EXCLUDE USING gist (
        car_id WITH =,
        daterange(pickup_date, return_date, '[)') WITH &&
    ) WHERE (status = 'CONFIRMED')
);

ALTER SEQUENCE reservation_number_seq OWNED BY reservations.reservation_id;

-- migrate:down

DROP TABLE reservations;
DROP TABLE cars;
DROP TABLE companies;
DROP TABLE locations;
DROP EXTENSION IF EXISTS btree_gist;
