"""The everyday units where the user is, read from their phone's timezone.

"Whats the weather in chicago tmrw" from a phone in the US got "about 2°C in the morning
climbing to 6°C", from a forecast page that wrote Celsius, and the user had to say "bro im
american give me fahrenheit" (jordan#87, #88, round 2, 2026-12-05). The reply copied the
page's units: nothing told it which the user reads. The phone sends its timezone with every
message, and a timezone names its country (``zone.tab``): the US and its territories, and
Liberia, measure the weather in Fahrenheit; the UK, temperatures in Celsius and roads in
miles; everyone else, metric.
"""

from __future__ import annotations

from app.core.timezone import resolve_timezone

# The timezones of the US, its territories and Liberia (``zone.tab``), with the old aliases
# a phone may still send; and the other places that read the weather in Fahrenheit: the
# Bahamas, Belize, the Cayman Islands, Palau, Micronesia and the Marshall Islands (review
# of #2886).
_IMPERIAL_ZONES = frozenset(
    {
        "Africa/Monrovia",
        "America/Adak",
        "America/Anchorage",
        "America/Atka",
        "America/Belize",
        "America/Boise",
        "America/Cayman",
        "America/Chicago",
        "America/Denver",
        "America/Detroit",
        "America/Fort_Wayne",
        "America/Indiana/Indianapolis",
        "America/Indiana/Knox",
        "America/Indiana/Marengo",
        "America/Indiana/Petersburg",
        "America/Indiana/Tell_City",
        "America/Indiana/Vevay",
        "America/Indiana/Vincennes",
        "America/Indiana/Winamac",
        "America/Indianapolis",
        "America/Juneau",
        "America/Kentucky/Louisville",
        "America/Kentucky/Monticello",
        "America/Los_Angeles",
        "America/Louisville",
        "America/Menominee",
        "America/Metlakatla",
        "America/Nassau",
        "America/New_York",
        "America/Nome",
        "America/North_Dakota/Beulah",
        "America/North_Dakota/Center",
        "America/North_Dakota/New_Salem",
        "America/Phoenix",
        "America/Puerto_Rico",
        "America/Shiprock",
        "America/Sitka",
        "America/St_Thomas",
        "America/Virgin",
        "America/Yakutat",
        "Pacific/Chuuk",
        "Pacific/Guam",
        "Pacific/Honolulu",
        "Pacific/Johnston",
        "Pacific/Kosrae",
        "Pacific/Kwajalein",
        "Pacific/Majuro",
        "Pacific/Midway",
        "Pacific/Pago_Pago",
        "Pacific/Palau",
        "Pacific/Pohnpei",
        "Pacific/Ponape",
        "Pacific/Saipan",
        "Pacific/Samoa",
        "Pacific/Truk",
        "Pacific/Wake",
        "Pacific/Yap",
    }
)
_UK_ZONES = frozenset(
    {"Europe/London", "Europe/Belfast", "Europe/Guernsey", "Europe/Isle_of_Man", "Europe/Jersey"}
)
_UK_ALIASES = frozenset({"GB", "GB-Eire"})

# The units where the phone is: a page's Celsius forecast went to a user in Chicago as
# Celsius (jordan#87). A school problem keeps the units it is set in. Said in the clock line
# and beside the search's pages, one sentence so the two never drift (review of #2886).
EVERYDAY_UNITS_RULE = (
    "Where they are, everyday measures are in {units}: give the weather, a trip, a recipe "
    "or a body's height and weight in these, converting a page's or your own, unless they "
    "ask for others; a school problem keeps its own units."
)

IMPERIAL_UNITS = "°F, miles, mph, pounds, feet and inches"
UK_UNITS = "°C, miles and mph, kg, metres"
METRIC_UNITS = "°C, km, km/h, kg, metres"


def everyday_units(timezone: str | None) -> str | None:
    """The units people read the weather, a trip, a recipe or their weight in where the
    phone is; None when its timezone says nothing of a country (none sent, UTC)."""
    # The name as sent first: an alias such as "US/Eastern" is missing from some tz
    # databases (CI's), where it resolves to UTC.
    sent = (timezone or "").strip()
    if sent in _IMPERIAL_ZONES or sent.startswith("US/"):
        return IMPERIAL_UNITS
    if sent in _UK_ZONES or sent in _UK_ALIASES:
        return UK_UNITS
    zone = resolve_timezone(timezone).key
    if "/" not in zone or zone.startswith("Etc/"):
        return None
    return METRIC_UNITS


def units_rule(timezone: str | None) -> str | None:
    """``EVERYDAY_UNITS_RULE`` for where the phone is; None when its timezone names no country."""
    units = everyday_units(timezone)
    return EVERYDAY_UNITS_RULE.format(units=units) if units else None
