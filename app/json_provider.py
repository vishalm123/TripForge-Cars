"""JSON output rules for the whole app."""

from datetime import UTC, date, datetime
from decimal import Decimal

from flask.json.provider import DefaultJSONProvider


class ContractJSONProvider(DefaultJSONProvider):
    """Send money and dates the way the contract says.

    Money: Flask's default turns Decimal into "39.99". Money stays Decimal everywhere
    in Python and is converted only here, at the JSON boundary. Values are
    NUMERIC(10,2), so float() prints them back exactly (39.99, not 39.990000001).

    Dates: Flask's default is "Mon, 15 Mar 2027 00:00:00 GMT". The contract wants
    "2027-03-15" for a day and "2026-12-27T21:30:00.000Z" (UTC) for a moment.
    """

    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return float(o)
        # datetime first: every datetime is also a date.
        if isinstance(o, datetime):
            utc = o.astimezone(UTC).isoformat(timespec="milliseconds")
            return utc.replace("+00:00", "Z")
        if isinstance(o, date):
            return o.isoformat()
        return DefaultJSONProvider.default(o)
