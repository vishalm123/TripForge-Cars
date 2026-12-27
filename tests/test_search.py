"""GET /api/cars: which cars are found, in what order, and which queries are rejected.

The rows are listed above SEED in conftest.py. In short, LAX has CAR-1 (free),
CAR-2 (booked 10 to 15 April) and CAR-3 (inactive).
"""

import pytest


def search(client, **params):
    return client.get("/api/cars", query_string=params)


def car_ids(response):
    assert response.status_code == 200, response.json
    return [car["car_id"] for car in response.json["data"]]


def test_returns_active_cars_in_the_city(client):
    response = search(client, city="LAX")

    assert car_ids(response) == ["CAR-1", "CAR-2"]  # not CAR-3: inactive
    assert response.json["pagination"] == {"limit": 20, "offset": 0, "total": 2}


# CAR-2 is booked for [10 April, 15 April): taken on the 10th, free on the 15th.
@pytest.mark.parametrize(
    ("pickup", "return_", "expected"),
    [
        pytest.param("04-10", "04-15", ["CAR-1"], id="same dates"),
        pytest.param("04-11", "04-12", ["CAR-1"], id="inside the booking"),
        pytest.param("04-08", "04-20", ["CAR-1"], id="around the booking"),
        pytest.param("04-08", "04-11", ["CAR-1"], id="overlaps the first day"),
        pytest.param("04-14", "04-18", ["CAR-1"], id="overlaps the last day"),
        pytest.param("04-15", "04-18", ["CAR-1", "CAR-2"], id="starts on return day"),
        pytest.param("04-07", "04-10", ["CAR-1", "CAR-2"], id="ends on pickup day"),
    ],
)
def test_only_returns_cars_free_for_the_dates(client, pickup, return_, expected):
    response = search(
        client,
        city="LAX",
        pickup_date=f"2027-{pickup}",
        return_date=f"2027-{return_}",
    )

    assert car_ids(response) == expected
    assert response.json["pagination"]["total"] == len(expected)


def test_dates_add_the_total_price(client):
    dates = {"pickup_date": "2027-04-10", "return_date": "2027-04-15"}
    [car] = search(client, city="LAX", **dates).json["data"]

    assert car["available"] is True
    assert car["days"] == 5
    assert car["total_price_usd"] == 199.95  # 5 x 39.99


def test_without_dates_there_is_no_total(client):
    car = search(client, city="LAX").json["data"][0]

    assert car["daily_price_usd"] == 39.99
    assert not {"available", "days", "total_price_usd"} & car.keys()


def test_filters_by_category(client):
    assert car_ids(search(client, city="LAX", category="SUV")) == ["CAR-2"]


def test_sorts_by_most_seats(client):
    assert car_ids(search(client, city="LAX", sort="seats")) == ["CAR-2", "CAR-1"]


def test_paging_keeps_the_total(client):
    second = search(client, city="LAX", limit=1, offset=1)
    past_the_end = search(client, city="LAX", limit=1, offset=5)

    assert car_ids(second) == ["CAR-2"]
    assert second.json["pagination"] == {"limit": 1, "offset": 1, "total": 2}
    assert car_ids(past_the_end) == []
    assert past_the_end.json["pagination"]["total"] == 2


@pytest.mark.parametrize(
    ("params", "field"),
    [
        pytest.param({}, "city", id="no city"),
        pytest.param({"city": "XYZ"}, "city", id="unknown city"),
        pytest.param({"city": ["LAX", "NYC"]}, "city", id="city given twice"),
        pytest.param({"city": "LAX", "limit": 101}, "limit", id="limit too high"),
        pytest.param(
            {"city": "LAX", "pickup_date": "2027-04-10"},
            "return_date",
            id="only one date",
        ),
        pytest.param(
            {
                "city": "LAX",
                "pickup_date": "2027-04-10",
                "return_date": "2027-04-10",
            },
            "return_date",
            id="same day",
        ),
    ],
)
def test_rejects_bad_queries(client, params, field):
    response = search(client, **params)

    assert response.status_code == 400
    error = response.json["error"]
    assert error["code"] == "VALIDATION_ERROR"
    assert [detail["field"] for detail in error["details"]] == [field]
