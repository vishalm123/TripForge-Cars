"""Request validation for the cars API (rules from docs/openapi.yaml).

Plain data in, plain data out: no Flask app or request needed, so the rules can
be unit-tested directly. Routes pass `request.args` (or a JSON body) in and get
back a validated model, or a RequestValidationError whose `details` the error
handler turns into a 400 VALIDATION_ERROR response.
"""

import re
import unicodedata
from datetime import date
from typing import Annotated, Literal, Self

from pydantic import (
    AfterValidator,
    BaseModel,
    BeforeValidator,
    ConfigDict,
    Field,
    ValidationError,
    model_validator,
)
from pydantic_core import PydanticCustomError
from werkzeug.datastructures import MultiDict

# Shared TripForge world (same values as db/seed/generate.py and the spec).
WINDOW_START = date(2027, 3, 1)
WINDOW_END = date(2027, 5, 31)
MAX_RENTAL_DAYS = 30

City = Literal["NYC", "LAX", "SFO", "MIA", "CHI"]
Category = Literal["ECONOMY", "COMPACT", "MIDSIZE", "SUV", "MINIVAN", "LUXURY"]
Sort = Literal["price", "seats"]

CAR_ID_PATTERN = r"^CAR-[0-9]+$"
RESERVATION_ID_PATTERN = r"^RS-[0-9]+$"
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}")


class RequestValidationError(Exception):
    """Bad client input. `details` is a list of {"field", "issue"} dicts."""

    def __init__(self, details: list[dict[str, str]]):
        super().__init__("Request validation failed")
        self.details = details


def _issue(field: str, message: str) -> PydanticCustomError:
    # A custom error type keeps the message clean ("must be ...", no
    # "Value error, " prefix) and carries the field for cross-field rules.
    return PydanticCustomError("tripforge", message, {"field": field})


def _iso_date(value: object) -> object:
    # Pydantic's own date parsing also accepts timestamps and other formats;
    # the contract allows exactly YYYY-MM-DD.
    if not isinstance(value, str) or not _ISO_DATE.fullmatch(value):
        raise PydanticCustomError("tripforge", "must be a date in YYYY-MM-DD format")
    try:
        return date.fromisoformat(value)
    except ValueError:  # e.g. 2027-02-30
        raise PydanticCustomError("tripforge", "is not a real calendar date") from None


IsoDate = Annotated[date, BeforeValidator(_iso_date)]


def _no_control_characters(value: str) -> str:
    # Postgres text cannot store NUL (that would be a 500), and a line break or
    # tab has no place in a name.
    if any(unicodedata.category(char) == "Cc" for char in value):
        raise PydanticCustomError("tripforge", "must not contain control characters")
    return value


class _RentalPeriod(BaseModel):
    """Optional pickup/return dates with the shared rental rules."""

    # Unknown query parameters are ignored (the spec doesn't forbid them).
    model_config = ConfigDict(frozen=True, str_strip_whitespace=True)

    pickup_date: IsoDate | None = None
    return_date: IsoDate | None = None

    @model_validator(mode="after")
    def _check_period(self) -> Self:
        pickup, ret = self.pickup_date, self.return_date
        if pickup is None and ret is None:
            return self
        if pickup is None:
            raise _issue("pickup_date", "is required when return_date is given")
        if ret is None:
            raise _issue("return_date", "is required when pickup_date is given")
        for field, value in (("pickup_date", pickup), ("return_date", ret)):
            if not WINDOW_START <= value <= WINDOW_END:
                raise _issue(field, f"must be between {WINDOW_START} and {WINDOW_END}")
        if ret <= pickup:
            raise _issue("return_date", "must be after pickup_date")
        if (ret - pickup).days > MAX_RENTAL_DAYS:
            raise _issue("return_date", f"rental can be at most {MAX_RENTAL_DAYS} days")
        return self

    @property
    def has_dates(self) -> bool:
        return self.pickup_date is not None

    @property
    def days(self) -> int | None:
        if self.pickup_date is None or self.return_date is None:
            return None
        return (self.return_date - self.pickup_date).days


class CarSearchQuery(_RentalPeriod):
    """GET /api/cars"""

    city: City
    category: Category | None = None
    sort: Sort = "price"
    limit: int = Field(default=20, ge=1, le=100)
    offset: int = Field(default=0, ge=0)


class CarDetailsQuery(_RentalPeriod):
    """GET /api/cars/{car_id}"""

    car_id: str = Field(pattern=CAR_ID_PATTERN)


class ReservationRequest(_RentalPeriod):
    """POST /api/reservations (JSON body)"""

    # The contract allows no extra fields: a client sending "price" should hear
    # that it is not accepted, not have it silently ignored.
    model_config = ConfigDict(extra="forbid")

    car_id: str = Field(pattern=CAR_ID_PATTERN)
    # Required here, unlike search: no `| None`, no default.
    pickup_date: IsoDate
    return_date: IsoDate
    driver_name: Annotated[str, AfterValidator(_no_control_characters)] = Field(
        min_length=1, max_length=100
    )


class ReservationIdPath(BaseModel):
    """GET /api/reservations/{reservation_id}"""

    reservation_id: str = Field(pattern=RESERVATION_ID_PATTERN)


def parse_search_args(args: MultiDict[str, str]) -> CarSearchQuery:
    return _parse(CarSearchQuery, args)


def parse_details_args(car_id: str, args: MultiDict[str, str]) -> CarDetailsQuery:
    return _parse(CarDetailsQuery, args, car_id=car_id)


def parse_reservation(body: object) -> ReservationRequest:
    """`body` is any parsed JSON value: a client can also send a list or null."""
    if not isinstance(body, dict):
        raise RequestValidationError(
            [{"field": "body", "issue": "must be a JSON object"}]
        )
    return _validate(ReservationRequest, body)


def parse_reservation_id(reservation_id: str) -> str:
    data = {"reservation_id": reservation_id}
    return _validate(ReservationIdPath, data).reservation_id


def _parse[M: _RentalPeriod](
    model: type[M], args: MultiDict[str, str], **extra: str
) -> M:
    # ?city=LAX&city=NYC is ambiguous: reject it instead of silently using one.
    repeated = [
        {"field": key, "issue": "must be given only once"}
        for key in args
        if len(args.getlist(key)) > 1
    ]
    if repeated:
        raise RequestValidationError(repeated)

    return _validate(model, {**args.to_dict(), **extra})


def _validate[M: BaseModel](model: type[M], data: dict) -> M:
    try:
        return model.model_validate(data)
    except ValidationError as e:
        raise RequestValidationError(_details(e)) from None


def _details(error: ValidationError) -> list[dict[str, str]]:
    details = []
    for err in error.errors(include_url=False, include_input=False):
        ctx = err.get("ctx") or {}
        # Field errors carry their location; cross-field errors carry ctx.field.
        field = ctx.get("field") or ".".join(str(part) for part in err["loc"])
        if err["type"] == "missing":
            issue = "is required"
        elif err["type"] == "string_pattern_mismatch":
            prefix = "RS" if field == "reservation_id" else "CAR"
            issue = f"must look like {prefix}-123"
        elif err["type"] == "extra_forbidden":
            issue = "is not an accepted field"
        elif err["type"] == "string_too_short":
            issue = "must not be empty"
        else:
            issue = err["msg"]
        details.append({"field": field, "issue": issue})
    return details
