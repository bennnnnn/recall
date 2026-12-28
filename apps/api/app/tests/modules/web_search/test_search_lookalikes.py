"""Search gates the behavior sweep found too eager or too shy."""

import pytest

from app.modules.web_search import names_its_place


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("Best Ethiopian restaurant in DC that's open right now?", True),
        ("Get directions to Bole airport from Piassa", True),
        ("What's open near me in Bole?", True),
        ("best pizza in town?", False),
        ("Directions to the airport", False),
        ("coffee near me", False),
        ("In my area, best tacos?", False),
    ],
)
def test_names_its_place(text: str, named: bool) -> None:
    assert names_its_place(text) is named


def test_a_train_problem_is_not_a_distance_from_the_user() -> None:
    from app.modules.web_search.geo_intent import is_geo_query

    assert not is_geo_query(
        "A train leaves at 9am and travels at 60 km/h. How far has it gone by 11:30am?"
    )
    assert is_geo_query("how far is the airport")


@pytest.mark.parametrize(
    ("text", "geo"),
    [
        # A speed unit glued to its number is still a motion problem.
        ("car doing 90km/h, how far does it go in 4 s in metres", False),
        ("a cyclist rides at 5m/s for 2 minutes how far does she go", False),
        ("A ball is thrown at 30° above the horizontal. how far does it go?", False),
        # A place the season kicked off in is still a trip from the user.
        ("how far is the stadium where they kicked off the season", True),
        ("how far is the nearest pharmacy from me", True),
    ],
)
def test_a_glued_speed_unit_is_motion_and_a_kick_off_is_a_place(text: str, geo: bool) -> None:
    from app.modules.web_search.geo_intent import is_geo_query

    assert is_geo_query(text) is geo


@pytest.mark.parametrize(
    ("text", "geo"),
    [
        # 2026-11-01: two distances made a search around the user an exercise.
        ("Find coffee shops near me within 2 km, max 5 km", True),
        ("Is the nearest pharmacy near me open? I can walk 2 km, maybe 3 km", True),
        ("restaurants close to me, 1 km or 2 km", True),
        ("Will it rain near me? I'm cycling 20 km, maybe 30 km", True),
        ("Will it rain in my area? I cycle 20 km, maybe 30 km", True),
        # An exercise says "nearby", "the nearest X to me", "from me", "from here", "where
        # I am" and "my house", and asks how far: it stays one.
        ("A ball is thrown at 10 m/s towards a nearby wall 5 m away. How far does it go?", False),
        ("Round 2.45 m and 3.75 m to the nearest metre", False),
        ("A lamp 2 m from me and 3 m above the floor. How far is the lamp from my head?", False),
        ("I walk 4 km east then 3 km north to my house. How far is it in a straight line?", False),
        ("I walk 2 km from my house then 3 km east. How far am I from my house?", False),
        (
            "I walk 4 km to the nearest corner then 3 km to my house. How far is it in a "
            "straight line?",
            False,
        ),
        ("I walk 5 km from here, then 3 km north. How far am I from here?", False),
        (
            "The nearest wall to me is 3 m away. If I throw a ball at 5 m/s, how long until it "
            "hits?",
            False,
        ),
        ("A ball is 5 m from where I am and rolls 3 m closer. How far is it now?", False),
        (
            "I throw a ball from where I am standing at 10 m/s at 30°. It lands 9 m away. How "
            "far is it from where I am?",
            False,
        ),
    ],
)
def test_where_the_user_is_outweighs_stated_distances(text: str, geo: bool) -> None:
    from app.modules.web_search.geo_intent import is_geo_query

    assert is_geo_query(text) is geo


@pytest.mark.parametrize(
    "text",
    [
        # How far something moved: the car of the problem before, not the user.
        "how far did it go in that time",
        "how far did it go?",
        "how far will the ball travel",
        "how far did they get before it rained",
        # A walk across or around something takes that thing's length.
        "How long does it take to walk across the Brooklyn Bridge?",
        "how long does it take to walk around Central Park",
        "how long does it take to drive across the US",
        "how long is the walk across the Golden Gate Bridge",
        # Departure and arrival times make the trip length a sum.
        "a bus leaves at 7:15am and arrives at 9:40am how long is the trip",
        "the train departs at 08:10 and arrives in Adama at 10:25. how long is the journey",
        "my flight leaves at 11pm and lands at 6:30am, how long is the flight",
        "I leave at 7:15am and arrive at 9:40am, how long is my commute?",
        # A stated amount converted to another unit.
        "how many miles is a 5k run?",
        "how many km is a half marathon",
        "how many km is 10 miles",
        "how many minutes are in 2.5 hours",
        "how many minutes in a day",
    ],
)
def test_a_trip_the_question_measures_itself_is_not_from_the_user(text: str) -> None:
    from app.modules.web_search.geo_intent import is_distance_query, is_geo_query

    assert not is_distance_query(text)
    assert not is_geo_query(text)


@pytest.mark.parametrize(
    "text",
    [
        "how far is it to the airport",
        "how far is the stadium from here",
        "how long does it take to walk to the station",
        "how long does it take to walk over to my friend's place",
        "how long does it take to drive to the airport",
        # A deadline is not an arrival time.
        "I leave at 5pm and need to arrive by 7pm, how long is the drive?",
        "I leave at 5pm, how long is the drive to the airport?",
        "how long is the trip",
        "how long is the drive",
        "how many miles is it to Hawassa",
        "how many miles is the airport from here",
        "how many minutes is the drive to work",
    ],
)
def test_a_trip_from_the_user_still_needs_their_location(text: str) -> None:
    from app.modules.web_search.geo_intent import is_distance_query

    assert is_distance_query(text)


@pytest.mark.parametrize(
    ("text", "local"),
    [
        # Another world has no forecast and is not where the user is.
        ("whats the weather like on venus", False),
        ("what's the temperature on the moon", False),
        ("weather on mars", False),
        # A named mountain or lake is a place of its own.
        ("what's the weather like on Mount Kenya", False),
        ("what's the weather like on lake tana this weekend", False),
        # A day, the weekend or a birthday is still the user's own weather.
        ("what's the weather like on saturday", True),
        ("what's the weather on the weekend", True),
        ("what's the weather like on my birthday", True),
        ("is it going to rain on sunday", True),
        ("what's the weather like today? also why is venus so hot", True),
    ],
)
def test_weather_on_a_place_or_on_a_day(text: str, local: bool) -> None:
    from app.modules.web_search.geo_intent import is_local_weather_query

    assert is_local_weather_query(text) is local


@pytest.mark.parametrize(
    ("text", "named"),
    [
        ("How long does it take to walk across the Brooklyn Bridge?", True),
        ("can we fly over the Grand Canyon", True),
        ("cafes near the Eiffel Tower", True),
        ("how long does it take to walk across the bridge", False),
    ],
)
def test_names_its_place_after_the(text: str, named: bool) -> None:
    assert names_its_place(text) is named


# A Class 8 book's "The lowest temperature at which a substance catches fire is called
# its a) Ignition temperature …" searched as weather and cited a YouTube comment
# (2026-10-30): a temperature science asks about is no forecast.
@pytest.mark.parametrize(
    ("text", "weather"),
    [
        (
            "The lowest temperature at which a substance catches fire is called its "
            "a) Ignition temperature b) Maximum temperature c) Room temperature",
            False,
        ),
        ("What is the temperature in kelvin of boiling water?", False),
        ("What is the temperature of the sun?", False),
        ("What is the temperature in Paris?", True),
        ("whats the temperature in nyc", True),
        ("what is the temperature of the water at Santa Monica beach today", True),
        ("temperature at the beach today", True),
    ],
)
def test_a_science_temperature_is_no_forecast(text: str, weather: bool) -> None:
    from app.modules.web_search.patterns import is_weather_request

    assert is_weather_request(text) is weather


@pytest.mark.parametrize(
    ("text", "forecast"),
    [
        # The word itself, on one line: a definition word before it or after it.
        ("what's the weather today? what does weather mean", False),
        ("what's the weather today, the meaning of the word weather", False),
        ("what's the weather today\nmeaning of life", True),
        ("what's the weather today\nthe definition of a cloud", True),
        # A science temperature is no forecast unless its sentence names a day.
        ("what's the weather today and the temperature of water", False),
        ("what's the weather and the temperature of the water at the beach today", True),
        ("what's the weather today? The temperature of water. Today it rained", False),
    ],
)
def test_what_reads_on_to_a_line_or_sentence_end(text: str, forecast: bool) -> None:
    from app.modules.web_search.patterns import is_weather_request

    assert is_weather_request(text) is forecast


# CX-2 (2026-11-22): "weather … meaning" and a science temperature with no day were
# alternatives of one pattern, retried at each "weather" or "temperature" of a long line
# and read on to its end: 320 ms on one 32k line, asked several times a turn.
_LONG_WEATHER = {
    "weather words": "weather ",
    "definition words": "meaning ",
    "temperatures": "temperature of water ",
}


@pytest.mark.wall_clock
@pytest.mark.parametrize("unit", _LONG_WEATHER.values(), ids=_LONG_WEATHER)
def test_a_32k_weather_line_is_read_in_linear_time(unit: str) -> None:
    import time

    from app.modules.web_search.patterns import is_weather_request

    text = "what's the weather today " + unit * (32_000 // len(unit)) + "today"
    started = time.perf_counter()
    is_weather_request(text)
    seconds = time.perf_counter() - started
    assert seconds < 0.15, f"{seconds:.3f}s on 32k characters"


@pytest.mark.parametrize(
    ("text", "near"),
    [
        ("what is the best country to live in?", False),
        ("What's the best city to retire in?", False),
        ("who is the best player in the world?", False),
        ("what is the best way to invest in stocks?", False),
        ("best pizza in town?", True),
        ("what's the best gym in my area?", True),
        ("best gym in the downtown area?", True),
        ("best coffee around here?", True),
        ("Best tacos in Austin?", True),
    ],
)
def test_best_in_is_nearby_only_with_a_place(text: str, near: bool) -> None:
    from app.modules.web_search.geo_intent import is_proximity_query

    assert is_proximity_query(text) is near
