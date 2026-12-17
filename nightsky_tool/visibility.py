from __future__ import annotations

from .models import SkyObject


MIN_VISIBILITY_SCORE = 1.0
MAX_VISIBILITY_SCORE = 10.0
MIN_LIMITING_MAGNITUDE = 0.25
MAX_LIMITING_MAGNITUDE = 7.0


def clamp_visibility_score(score: float) -> float:
    return max(MIN_VISIBILITY_SCORE, min(MAX_VISIBILITY_SCORE, score))


def score_to_limiting_magnitude(score: float) -> float:
    clamped = clamp_visibility_score(score)
    fraction = (clamped - MIN_VISIBILITY_SCORE) / (MAX_VISIBILITY_SCORE - MIN_VISIBILITY_SCORE)
    return MIN_LIMITING_MAGNITUDE + fraction * (
        MAX_LIMITING_MAGNITUDE - MIN_LIMITING_MAGNITUDE
    )


def limiting_magnitude_to_score(limiting_magnitude: float) -> float:
    fraction = (limiting_magnitude - MIN_LIMITING_MAGNITUDE) / (
        MAX_LIMITING_MAGNITUDE - MIN_LIMITING_MAGNITUDE
    )
    score = MIN_VISIBILITY_SCORE + fraction * (MAX_VISIBILITY_SCORE - MIN_VISIBILITY_SCORE)
    return clamp_visibility_score(score)


def effective_visibility_magnitude(sky_object: SkyObject) -> float:
    """Approximate perceived difficulty for prototype filtering.

    Deep-sky objects can be harder to see than their integrated magnitude suggests,
    while planets and the Moon are usually easier targets. A real version should
    replace this with surface brightness, angular size, moon phase, transparency,
    and exposure settings.
    """

    penalties = {
        "galaxy": 0.8,
        "nebula": 0.6,
        "cluster": 0.3,
        "planet": -0.4,
        "moon": -0.8,
        "sun": 0.0,
    }
    return sky_object.magnitude + penalties.get(sky_object.object_type, 0.0)


def twilight_phase(sun_altitude_deg: float) -> str:
    """Name of the sky state from the Sun's (refracted) altitude."""
    if sun_altitude_deg > -0.833:
        return "day"
    if sun_altitude_deg > -6.0:
        return "civil twilight"
    if sun_altitude_deg > -12.0:
        return "nautical twilight"
    if sun_altitude_deg > -18.0:
        return "astronomical twilight"
    return "night"


# Approximate naked-eye limiting magnitude of a clear sky versus the Sun's altitude.
# Heuristic interpolation of typical values: Venus/the Moon/Jupiter can be seen in
# daylight, the brightest stars appear in civil twilight, ~mag 4.5 at the end of
# nautical twilight, and the full dark-sky limit after astronomical twilight.
_TWILIGHT_LIMIT_POINTS = (
    (0.0, -4.0),
    (-6.0, 2.0),
    (-12.0, 4.5),
    (-18.0, MAX_LIMITING_MAGNITUDE),
)


def twilight_limiting_magnitude_cap(sun_altitude_deg: float) -> float:
    """Faintest magnitude the sky brightness allows, ignoring light pollution."""
    points = _TWILIGHT_LIMIT_POINTS
    if sun_altitude_deg >= points[0][0]:
        return points[0][1]
    for (alt_high, mag_high), (alt_low, mag_low) in zip(points, points[1:]):
        if alt_low <= sun_altitude_deg <= alt_high:
            fraction = (alt_high - sun_altitude_deg) / (alt_high - alt_low)
            return mag_high + fraction * (mag_low - mag_high)
    return points[-1][1]
