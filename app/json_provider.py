"""JSON output rules for the whole app."""

from decimal import Decimal

from flask.json.provider import DefaultJSONProvider


class ContractJSONProvider(DefaultJSONProvider):
    """Send Decimal money as a JSON number (the contract), not a string.

    Flask's default turns Decimal into "39.99". Money stays Decimal everywhere
    in Python and is converted only here, at the JSON boundary. Values are
    NUMERIC(10,2), so float() prints them back exactly (39.99, not 39.990000001).
    """

    @staticmethod
    def default(o):
        if isinstance(o, Decimal):
            return float(o)
        return DefaultJSONProvider.default(o)
