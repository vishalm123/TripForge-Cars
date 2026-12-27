"""Reservations: the API, the reserve form, and simultaneous bookings.

The rows are listed above SEED in conftest.py. In short: CAR-1 is free (its only
reservation is cancelled), CAR-2 is booked 10 to 15 April, CAR-3 is inactive.
"""

import threading
from collections import Counter

import pytest
from sqlalchemy import text

BOOKING = {
    "car_id": "CAR-1",
    "pickup_date": "2027-04-10",
    "return_date": "2027-04-15",
    "driver_name": "Avery Testwell",
}
SEEDED = 2  # reservations in SEED


def reserve(client, **changes):
    return client.post("/api/reservations", json={**BOOKING, **changes})


def count_reservations(session):
    return session.execute(text("SELECT count(*) FROM reservations")).scalar_one()


# API: successful bookings


def test_reserves_a_car(client, session):
    # CAR-1 has a cancelled reservation for these dates: it must not block.
    response = reserve(client)

    assert response.status_code == 201, response.json
    reservation = dict(response.json)
    assert reservation.pop("created_at").endswith("Z")
    assert reservation == {
        **BOOKING,
        "reservation_id": "RS-100002",
        "days": 5,
        "total_price_usd": 199.95,  # 5 x 39.99
        "status": "CONFIRMED",
        "is_synthetic": True,
    }
    assert count_reservations(session) == SEEDED + 1


def test_location_header_leads_to_the_reservation(client):
    created = reserve(client)
    fetched = client.get(created.headers["Location"])

    assert fetched.status_code == 200
    assert fetched.json == created.json


def test_a_reserved_car_disappears_from_search(client):
    reserve(client)
    dates = {"pickup_date": "2027-04-10", "return_date": "2027-04-15"}
    response = client.get("/api/cars", query_string={"city": "LAX", **dates})

    assert response.json["data"] == []


@pytest.mark.parametrize(
    ("pickup", "return_"),
    [
        pytest.param("2027-04-15", "2027-04-18", id="starts on return day"),
        pytest.param("2027-04-07", "2027-04-10", id="ends on pickup day"),
    ],
)
def test_back_to_back_bookings_are_allowed(client, pickup, return_):
    response = reserve(client, car_id="CAR-2", pickup_date=pickup, return_date=return_)

    assert response.status_code == 201, response.json


# API: rejected bookings


@pytest.mark.parametrize(
    ("changes", "status", "code"),
    [
        pytest.param({"car_id": "CAR-2"}, 409, "CONFLICT", id="already booked"),
        pytest.param(
            {
                "car_id": "CAR-2",
                "pickup_date": "2027-04-14",
                "return_date": "2027-04-18",
            },
            409,
            "CONFLICT",
            id="overlaps by one day",
        ),
        pytest.param({"car_id": "CAR-3"}, 409, "CONFLICT", id="inactive car"),
        pytest.param({"car_id": "CAR-999"}, 404, "NOT_FOUND", id="unknown car"),
    ],
)
def test_unavailable_cars_are_not_booked(client, session, changes, status, code):
    response = reserve(client, **changes)

    assert response.status_code == status
    assert response.json["error"]["code"] == code
    assert count_reservations(session) == SEEDED


@pytest.mark.parametrize(
    ("changes", "field"),
    [
        pytest.param({"price": 1}, "price", id="extra field"),
        pytest.param({"car_id": "abc"}, "car_id", id="bad car id"),
        pytest.param({"driver_name": "   "}, "driver_name", id="blank name"),
        pytest.param({"driver_name": "a\0b"}, "driver_name", id="null character"),
        pytest.param({"pickup_date": None}, "pickup_date", id="no pickup date"),
        pytest.param({"return_date": "2027-04-10"}, "return_date", id="same day"),
        pytest.param({"return_date": "2027-05-11"}, "return_date", id="31 days"),
    ],
)
def test_bad_fields_are_rejected(client, session, changes, field):
    response = reserve(client, **changes)

    assert response.status_code == 400
    error = response.json["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert [detail["field"] for detail in error["details"]] == [field]
    assert count_reservations(session) == SEEDED


@pytest.mark.parametrize("body", ["{broken", "[]", "null", ""])
def test_body_must_be_a_json_object(client, body):
    response = client.post(
        "/api/reservations", data=body, content_type="application/json"
    )

    assert response.status_code == 400
    assert response.json["error"]["details"][0]["field"] == "body"


@pytest.mark.parametrize(("reservation_id", "status"), [("RS-1", 404), ("abc", 400)])
def test_reading_a_reservation_that_does_not_exist(client, reservation_id, status):
    response = client.get(f"/api/reservations/{reservation_id}")

    assert response.status_code == status


# Simultaneous bookings


def test_only_one_of_many_simultaneous_bookings_wins(app, session):
    people = 10
    start_together = threading.Barrier(people)
    statuses = []

    def book():
        client = app.test_client()  # one each, like separate visitors
        start_together.wait()
        statuses.append(reserve(client).status_code)

    threads = [threading.Thread(target=book) for _ in range(people)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()

    # Exactly 409 for the others: a deadlock or timeout would show up as 503.
    assert Counter(statuses) == {201: 1, 409: people - 1}
    assert count_reservations(session) == SEEDED + 1


def test_bookings_of_the_same_car_wait_their_turn(app, session):
    # Without the row lock, simultaneous bookings sometimes deadlock (503). The
    # test above only notices that by luck; this one checks the lock itself.
    session.execute(text("SELECT 1 FROM cars WHERE car_id = 'CAR-1' FOR NO KEY UPDATE"))
    statuses = []
    booking = threading.Thread(
        target=lambda: statuses.append(reserve(app.test_client()).status_code)
    )
    booking.start()
    booking.join(timeout=0.5)
    assert booking.is_alive(), "the booking did not wait for the car's row lock"

    session.rollback()  # release the lock
    booking.join(timeout=5)
    assert statuses == [201]


# Web pages


def submit_form(client, car_id="CAR-1", **changes):
    form = {key: value for key, value in BOOKING.items() if key != "car_id"}
    return client.post(f"/cars/{car_id}/reserve", data={**form, **changes})


def test_form_books_and_redirects_to_the_confirmation(client, session):
    response = submit_form(client)

    # 303: refreshing the next page repeats a GET, never the booking.
    assert response.status_code == 303
    assert response.headers["Location"] == "/reservations/RS-100002"

    page = client.get(response.headers["Location"])
    assert page.status_code == 200
    assert "Your car is reserved" in page.text
    assert "$199.95" in page.text
    assert count_reservations(session) == SEEDED + 1


def test_form_explains_that_the_car_was_taken(client, session):
    response = submit_form(client, car_id="CAR-2")

    assert response.status_code == 409
    assert "this car was just booked" in response.text
    assert count_reservations(session) == SEEDED


def test_form_shows_a_message_for_a_missing_name(client, session):
    response = submit_form(client, driver_name="")

    assert response.status_code == 400
    assert "Please enter the driver&#39;s name" in response.text
    assert 'value="2027-04-10"' in response.text  # the dates are kept
    assert count_reservations(session) == SEEDED
