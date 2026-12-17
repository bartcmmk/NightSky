"""Sun, Moon and planet positions and brightness, computed at runtime.

- Planets: NASA/JPL "approximate positions" Keplerian elements (valid 1800-2050),
  with light-time correction. Positions are returned as J2000 astrometric RA/Dec;
  the observer pipeline in astronomy.py adds aberration, precession, nutation,
  parallax and refraction.
- Moon: Meeus ch. 47 (ELP-2000/82 truncated: 60 + 60 periodic terms), ~10" accuracy.
- Brightness: Mallama & Hilton (2018) planetary magnitude formulas (the ones JPL
  Horizons uses) and the standard lunar phase-magnitude law.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timezone
from functools import lru_cache

from .astronomy import (
    AU_KM,
    SPEED_OF_LIGHT_AU_PER_DAY,
    ecliptic_to_equatorial,
    julian_centuries_tt,
    matvec,
    normalize_degrees,
    radec_to_vector,
    sky_frame,
    vector_to_radec,
)
from .models import SkyObject


JPL_APPROX_URL = "https://ssd.jpl.nasa.gov/planets/approx_pos.html"
MOON_ALGORITHM_SOURCE = "Meeus, Astronomical Algorithms ch. 47 (ELP-2000/82 series)"
SUN_SOURCE = "Computed from JPL Earth-Moon barycentre orbital elements"

Vector = tuple[float, float, float]


@dataclass(frozen=True)
class OrbitalElements:
    semi_major_axis_au: float
    semi_major_axis_rate: float
    eccentricity: float
    eccentricity_rate: float
    inclination_deg: float
    inclination_rate: float
    mean_longitude_deg: float
    mean_longitude_rate: float
    longitude_perihelion_deg: float
    longitude_perihelion_rate: float
    longitude_node_deg: float
    longitude_node_rate: float
    magnitude: float  # typical magnitude, used only as a fallback


PLANET_ELEMENTS = {
    "mercury": OrbitalElements(
        0.38709927, 0.00000037, 0.20563593, 0.00001906, 7.00497902, -0.00594749,
        252.25032350, 149472.67411175, 77.45779628, 0.16047689, 48.33076593, -0.12534081,
        -0.4,
    ),
    "venus": OrbitalElements(
        0.72333566, 0.00000390, 0.00677672, -0.00004107, 3.39467605, -0.00078890,
        181.97909950, 58517.81538729, 131.60246718, 0.00268329, 76.67984255, -0.27769418,
        -4.2,
    ),
    "earth": OrbitalElements(
        1.00000261, 0.00000562, 0.01671123, -0.00004392, -0.00001531, -0.01294668,
        100.46457166, 35999.37244981, 102.93768193, 0.32327364, 0.0, 0.0,
        0.0,
    ),
    "mars": OrbitalElements(
        1.52371034, 0.00001847, 0.09339410, 0.00007882, 1.84969142, -0.00813131,
        -4.55343205, 19140.30268499, -23.94362959, 0.44441088, 49.55953891, -0.29257343,
        -1.0,
    ),
    "jupiter": OrbitalElements(
        5.20288700, -0.00011607, 0.04838624, -0.00013253, 1.30439695, -0.00183714,
        34.39644051, 3034.74612775, 14.72847983, 0.21252668, 100.47390909, 0.20469106,
        -2.2,
    ),
    "saturn": OrbitalElements(
        9.53667594, -0.00125060, 0.05386179, -0.00050991, 2.48599187, 0.00193609,
        49.95424423, 1222.49362201, 92.59887831, -0.41897216, 113.66242448, -0.28867794,
        0.5,
    ),
    "uranus": OrbitalElements(
        19.18916464, -0.00196176, 0.04725744, -0.00004397, 0.77263783, -0.00242939,
        313.23810451, 428.48202785, 170.95427630, 0.40805281, 74.01692503, 0.04240589,
        5.7,
    ),
    "neptune": OrbitalElements(
        30.06992276, 0.00026291, 0.00859048, 0.00005105, 1.77004347, 0.00035372,
        -55.12002969, 218.45945325, 44.96476227, -0.32241464, 131.78422574, -0.00508664,
        7.8,
    ),
}

PLANET_NAMES = ["mercury", "venus", "mars", "jupiter", "saturn", "uranus", "neptune"]


class SolarSystemEphemeris:
    def objects_at(self, moment: datetime) -> list[SkyObject]:
        return list(_objects_at_timestamp(moment.timestamp()))

    def planet_at(self, name: str, moment: datetime) -> SkyObject:
        return _planet_object(name, moment)

    def moon_at(self, moment: datetime) -> SkyObject:
        return _moon_object(moment)

    def sun_at(self, moment: datetime) -> SkyObject:
        return sun_object(moment)


@lru_cache(maxsize=32)
def _objects_at_timestamp(timestamp: float) -> tuple[SkyObject, ...]:
    moment = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    return tuple(
        [sun_object(moment), _moon_object(moment)]
        + [_planet_object(name, moment) for name in PLANET_NAMES]
    )


# --------------------------------------------------------------------------------------
# Planets and Sun
# --------------------------------------------------------------------------------------


def _signed_degrees(value: float) -> float:
    normalized = normalize_degrees(value)
    if normalized > 180.0:
        normalized -= 360.0
    return normalized


def _solve_kepler_degrees(mean_anomaly_deg: float, eccentricity: float) -> float:
    eccentric_anomaly = mean_anomaly_deg + math.degrees(eccentricity) * math.sin(
        math.radians(mean_anomaly_deg)
    )
    for _ in range(12):
        delta_mean = mean_anomaly_deg - (
            eccentric_anomaly
            - math.degrees(eccentricity) * math.sin(math.radians(eccentric_anomaly))
        )
        delta_e = delta_mean / (1 - eccentricity * math.cos(math.radians(eccentric_anomaly)))
        eccentric_anomaly += delta_e
        if abs(delta_e) <= 1e-6:
            break
    return eccentric_anomaly


def _heliocentric_ecliptic(name: str, centuries: float) -> Vector:
    """Heliocentric position in AU, J2000 ecliptic frame (JPL approximate elements)."""
    elements = PLANET_ELEMENTS[name]
    a = elements.semi_major_axis_au + elements.semi_major_axis_rate * centuries
    e = elements.eccentricity + elements.eccentricity_rate * centuries
    inclination = math.radians(elements.inclination_deg + elements.inclination_rate * centuries)
    mean_longitude = elements.mean_longitude_deg + elements.mean_longitude_rate * centuries
    perihelion = elements.longitude_perihelion_deg + elements.longitude_perihelion_rate * centuries
    node_deg = elements.longitude_node_deg + elements.longitude_node_rate * centuries
    node = math.radians(node_deg)
    argument_perihelion = math.radians(perihelion - node_deg)
    mean_anomaly = _signed_degrees(mean_longitude - perihelion)
    eccentric_anomaly = math.radians(_solve_kepler_degrees(mean_anomaly, e))

    x_prime = a * (math.cos(eccentric_anomaly) - e)
    y_prime = a * math.sqrt(1 - e * e) * math.sin(eccentric_anomaly)

    cos_omega, sin_omega = math.cos(argument_perihelion), math.sin(argument_perihelion)
    cos_node, sin_node = math.cos(node), math.sin(node)
    cos_i, sin_i = math.cos(inclination), math.sin(inclination)

    x = (cos_omega * cos_node - sin_omega * sin_node * cos_i) * x_prime + (
        -sin_omega * cos_node - cos_omega * sin_node * cos_i
    ) * y_prime
    y = (cos_omega * sin_node + sin_omega * cos_node * cos_i) * x_prime + (
        -sin_omega * sin_node + cos_omega * cos_node * cos_i
    ) * y_prime
    z = sin_omega * sin_i * x_prime + cos_omega * sin_i * y_prime
    return x, y, z


def _norm(v: Vector) -> float:
    return math.sqrt(v[0] * v[0] + v[1] * v[1] + v[2] * v[2])


def _sub(a: Vector, b: Vector) -> Vector:
    return (a[0] - b[0], a[1] - b[1], a[2] - b[2])


def _angle_between_deg(a: Vector, b: Vector) -> float:
    cosine = (a[0] * b[0] + a[1] * b[1] + a[2] * b[2]) / (_norm(a) * _norm(b))
    return math.degrees(math.acos(max(-1.0, min(1.0, cosine))))


@dataclass(frozen=True)
class PlanetState:
    geocentric_ecliptic_au: Vector  # light-time corrected, J2000 ecliptic
    heliocentric_distance_au: float
    earth_distance_au: float
    sun_earth_distance_au: float
    phase_angle_deg: float


def planet_state(name: str, moment: datetime) -> PlanetState:
    centuries = julian_centuries_tt(moment)
    earth = _heliocentric_ecliptic("earth", centuries)
    light_time_days = 0.0
    planet = _heliocentric_ecliptic(name, centuries)
    for _ in range(3):
        planet = _heliocentric_ecliptic(name, centuries - light_time_days / 36525.0)
        light_time_days = _norm(_sub(planet, earth)) / SPEED_OF_LIGHT_AU_PER_DAY
    geocentric = _sub(planet, earth)
    r = _norm(planet)
    delta = _norm(geocentric)
    big_r = _norm(earth)
    cos_phase = (r * r + delta * delta - big_r * big_r) / (2 * r * delta)
    return PlanetState(
        geocentric_ecliptic_au=geocentric,
        heliocentric_distance_au=r,
        earth_distance_au=delta,
        sun_earth_distance_au=big_r,
        phase_angle_deg=math.degrees(math.acos(max(-1.0, min(1.0, cos_phase)))),
    )


def _saturn_ring_tilt_deg(geocentric_ecliptic: Vector, centuries: float) -> float:
    """Saturnicentric latitude of Earth referred to the ring plane (Meeus ch. 45)."""
    x, y, z = geocentric_ecliptic
    longitude = math.atan2(y, x)
    latitude = math.atan2(z, math.hypot(x, y))
    inclination = math.radians(28.075216 - 0.012998 * centuries)
    node = math.radians(169.508470 + 1.394681 * centuries)
    sin_b = math.sin(inclination) * math.cos(latitude) * math.sin(longitude - node) - math.cos(
        inclination
    ) * math.sin(latitude)
    return math.degrees(math.asin(max(-1.0, min(1.0, sin_b))))


def planet_magnitude(name: str, state: PlanetState, centuries: float) -> float:
    """Apparent V magnitude, Mallama & Hilton (2018)."""
    a = state.phase_angle_deg
    distance_term = 5 * math.log10(state.heliocentric_distance_au * state.earth_distance_au)
    if name == "mercury":
        base = (
            -0.613 + 6.3280e-02 * a - 1.6336e-03 * a ** 2 + 3.3644e-05 * a ** 3
            - 3.4265e-07 * a ** 4 + 1.6893e-09 * a ** 5 - 3.0334e-12 * a ** 6
        )
    elif name == "venus":
        if a <= 163.7:
            base = -4.384 - 1.044e-03 * a + 3.687e-04 * a ** 2 - 2.814e-06 * a ** 3 + 8.938e-09 * a ** 4
        else:
            base = 236.05828 - 2.81914 * a + 8.39034e-03 * a ** 2
    elif name == "mars":
        base = -1.601 + 2.267e-02 * a - 1.302e-04 * a ** 2
    elif name == "jupiter":
        base = -9.395 - 3.7e-04 * a + 6.16e-04 * a ** 2
    elif name == "saturn":
        tilt = abs(math.radians(_saturn_ring_tilt_deg(state.geocentric_ecliptic_au, centuries)))
        base = -8.914 - 1.825 * math.sin(tilt) + 0.026 * a - 0.378 * math.sin(tilt) * math.exp(-2.25 * a)
    elif name == "uranus":
        base = -7.110 + 6.587e-03 * a + 1.045e-04 * a ** 2
    elif name == "neptune":
        base = -7.00 + 7.944e-03 * a + 9.617e-05 * a ** 2
    else:
        return PLANET_ELEMENTS[name].magnitude
    return base + distance_term


def _planet_object(name: str, moment: datetime) -> SkyObject:
    state = planet_state(name, moment)
    centuries = julian_centuries_tt(moment)
    ra_deg, dec_deg = vector_to_radec(ecliptic_to_equatorial(state.geocentric_ecliptic_au))
    magnitude = planet_magnitude(name, state, centuries)
    illuminated = (1 + math.cos(math.radians(state.phase_angle_deg))) / 2
    display_name = name.capitalize()
    return SkyObject(
        object_id=f"planet-{name}",
        name=display_name,
        object_type="planet",
        ra_deg=ra_deg,
        dec_deg=dec_deg,
        magnitude=round(magnitude, 2),
        description=(
            f"{display_name}: {state.earth_distance_au:.3f} AU away, "
            f"{illuminated * 100:.0f}% illuminated. Position from JPL Keplerian elements, "
            "brightness from Mallama & Hilton (2018)."
        ),
        source="NASA/JPL approximate planetary positions",
        source_url=JPL_APPROX_URL,
        catalog_id=f"jpl-approx-{name}",
        dynamic=True,
        distance_km=state.earth_distance_au * AU_KM,
        details={
            "distance_au": round(state.earth_distance_au, 4),
            "phase_angle_deg": round(state.phase_angle_deg, 2),
            "illuminated_fraction": round(illuminated, 3),
        },
    )


def sun_geocentric_ecliptic_au(moment: datetime) -> Vector:
    earth = _heliocentric_ecliptic("earth", julian_centuries_tt(moment))
    return (-earth[0], -earth[1], -earth[2])


def sun_object(moment: datetime) -> SkyObject:
    sun = sun_geocentric_ecliptic_au(moment)
    ra_deg, dec_deg = vector_to_radec(ecliptic_to_equatorial(sun))
    distance_au = _norm(sun)
    return SkyObject(
        object_id="sun",
        name="Sun",
        object_type="sun",
        ra_deg=ra_deg,
        dec_deg=dec_deg,
        magnitude=round(-26.74 + 5 * math.log10(distance_au), 2),
        description=(
            "The Sun. Never point a camera or your eyes at it without a certified "
            "solar filter."
        ),
        source=SUN_SOURCE,
        source_url=JPL_APPROX_URL,
        catalog_id="sun",
        dynamic=True,
        distance_km=distance_au * AU_KM,
        details={"distance_au": round(distance_au, 5)},
    )


# --------------------------------------------------------------------------------------
# Moon (Meeus ch. 47)
# --------------------------------------------------------------------------------------

# D, M, M', F, longitude coefficient (1e-6 deg), distance coefficient (1e-3 km)
MOON_LONGITUDE_DISTANCE_TERMS = (
    (0, 0, 1, 0, 6288774, -20905355), (2, 0, -1, 0, 1274027, -3699111),
    (2, 0, 0, 0, 658314, -2955968), (0, 0, 2, 0, 213618, -569925),
    (0, 1, 0, 0, -185116, 48888), (0, 0, 0, 2, -114332, -3149),
    (2, 0, -2, 0, 58793, 246158), (2, -1, -1, 0, 57066, -152138),
    (2, 0, 1, 0, 53322, -170733), (2, -1, 0, 0, 45758, -204586),
    (0, 1, -1, 0, -40923, -129620), (1, 0, 0, 0, -34720, 108743),
    (0, 1, 1, 0, -30383, 104755), (2, 0, 0, -2, 15327, 10321),
    (0, 0, 1, 2, -12528, 0), (0, 0, 1, -2, 10980, 79661),
    (4, 0, -1, 0, 10675, -34782), (0, 0, 3, 0, 10034, -23210),
    (4, 0, -2, 0, 8548, -21636), (2, 1, -1, 0, -7888, 24208),
    (2, 1, 0, 0, -6766, 30824), (1, 0, -1, 0, -5163, -8379),
    (1, 1, 0, 0, 4987, -16675), (2, -1, 1, 0, 4036, -12831),
    (2, 0, 2, 0, 3994, -10445), (4, 0, 0, 0, 3861, -11650),
    (2, 0, -3, 0, 3665, 14403), (0, 1, -2, 0, -2689, -7003),
    (2, 0, -1, 2, -2602, 0), (2, -1, -2, 0, 2390, 10056),
    (1, 0, 1, 0, -2348, 6322), (2, -2, 0, 0, 2236, -9884),
    (0, 1, 2, 0, -2120, 5751), (0, 2, 0, 0, -2069, 0),
    (2, -2, -1, 0, 2048, -4950), (2, 0, 1, -2, -1773, 4130),
    (2, 0, 0, 2, -1595, 0), (4, -1, -1, 0, 1215, -3958),
    (0, 0, 2, 2, -1110, 0), (3, 0, -1, 0, -892, 3258),
    (2, 1, 1, 0, -810, 2616), (4, -1, -2, 0, 759, -1897),
    (0, 2, -1, 0, -713, -2117), (2, 2, -1, 0, -700, 2354),
    (2, 1, -2, 0, 691, 0), (2, -1, 0, -2, 596, 0),
    (4, 0, 1, 0, 549, -1423), (0, 0, 4, 0, 537, -1117),
    (4, -1, 0, 0, 520, -1571), (1, 0, -2, 0, -487, -1739),
    (2, 1, 0, -2, -399, 0), (0, 0, 2, -2, -381, -4421),
    (1, 1, 1, 0, 351, 0), (3, 0, -2, 0, -340, 0),
    (4, 0, -3, 0, 330, 0), (2, -1, 2, 0, 327, 0),
    (0, 2, 1, 0, -323, 1165), (1, 1, -1, 0, 299, 0),
    (2, 0, 3, 0, 294, 0), (2, 0, -1, -2, 0, 8752),
)

# D, M, M', F, latitude coefficient (1e-6 deg)
MOON_LATITUDE_TERMS = (
    (0, 0, 0, 1, 5128122), (0, 0, 1, 1, 280602), (0, 0, 1, -1, 277693),
    (2, 0, 0, -1, 173237), (2, 0, -1, 1, 55413), (2, 0, -1, -1, 46271),
    (2, 0, 0, 1, 32573), (0, 0, 2, 1, 17198), (2, 0, 1, -1, 9266),
    (0, 0, 2, -1, 8822), (2, -1, 0, -1, 8216), (2, 0, -2, -1, 4324),
    (2, 0, 1, 1, 4200), (2, 1, 0, -1, -3359), (2, -1, -1, 1, 2463),
    (2, -1, 0, 1, 2211), (2, -1, -1, -1, 2065), (0, 1, -1, -1, -1870),
    (4, 0, -1, -1, 1828), (0, 1, 0, 1, -1794), (0, 0, 0, 3, -1749),
    (0, 1, -1, 1, -1565), (1, 0, 0, 1, -1491), (0, 1, 1, 1, -1475),
    (0, 1, 1, -1, -1410), (0, 1, 0, -1, -1344), (1, 0, 0, -1, -1335),
    (0, 0, 3, 1, 1107), (4, 0, 0, -1, 1021), (4, 0, -1, 1, 833),
    (0, 0, 1, -3, 777), (4, 0, -2, 1, 671), (2, 0, 0, -3, 607),
    (2, 0, 2, -1, 596), (2, -1, 1, -1, 491), (2, 0, -2, 1, -451),
    (0, 0, 3, -1, 439), (2, 0, 2, 1, 422), (2, 0, -3, -1, 421),
    (2, 1, -1, 1, -366), (2, 1, 0, 1, -351), (4, 0, 0, 1, 331),
    (2, -1, 1, 1, 315), (2, -2, 0, -1, 302), (0, 0, 1, 3, -283),
    (2, 1, 1, -1, -229), (1, 1, 0, -1, 223), (1, 1, 0, 1, 223),
    (0, 1, -2, -1, -220), (2, 1, -1, -1, -220), (1, 0, 1, 1, -185),
    (2, -1, -2, -1, 181), (0, 1, 2, 1, -177), (4, 0, -2, -1, 176),
    (4, -1, -1, -1, 166), (1, 0, 1, -1, -164), (4, 0, 1, -1, 132),
    (1, 0, -1, -1, -119), (4, -1, 0, -1, 115), (2, -2, 0, 1, 107),
)


def moon_geocentric(moment: datetime) -> tuple[float, float, float]:
    """Return the Moon's geocentric ecliptic (longitude, latitude) of date in degrees
    (mean equinox of date, no nutation) and its distance in km."""
    t = julian_centuries_tt(moment)
    mean_longitude = 218.3164477 + 481267.88123421 * t - 0.0015786 * t ** 2 + t ** 3 / 538841 - t ** 4 / 65194000
    elongation = 297.8501921 + 445267.1114034 * t - 0.0018819 * t ** 2 + t ** 3 / 545868 - t ** 4 / 113065000
    sun_anomaly = 357.5291092 + 35999.0502909 * t - 0.0001536 * t ** 2 + t ** 3 / 24490000
    moon_anomaly = 134.9633964 + 477198.8675055 * t + 0.0087414 * t ** 2 + t ** 3 / 69699 - t ** 4 / 14712000
    latitude_argument = 93.2720950 + 483202.0175233 * t - 0.0036539 * t ** 2 - t ** 3 / 3526000 + t ** 4 / 863310000
    a1 = math.radians(119.75 + 131.849 * t)
    a2 = math.radians(53.09 + 479264.290 * t)
    a3 = math.radians(313.45 + 481266.484 * t)
    e = 1 - 0.002516 * t - 0.0000074 * t * t

    d, m, mp, f = (math.radians(normalize_degrees(x)) for x in (elongation, sun_anomaly, moon_anomaly, latitude_argument))
    lp = math.radians(normalize_degrees(mean_longitude))

    sum_l = 0.0
    sum_r = 0.0
    for cd, cm, cmp, cf, coef_l, coef_r in MOON_LONGITUDE_DISTANCE_TERMS:
        argument = cd * d + cm * m + cmp * mp + cf * f
        factor = e ** abs(cm)
        sum_l += coef_l * factor * math.sin(argument)
        sum_r += coef_r * factor * math.cos(argument)

    sum_b = 0.0
    for cd, cm, cmp, cf, coef_b in MOON_LATITUDE_TERMS:
        argument = cd * d + cm * m + cmp * mp + cf * f
        sum_b += coef_b * (e ** abs(cm)) * math.sin(argument)

    sum_l += 3958 * math.sin(a1) + 1962 * math.sin(lp - f) + 318 * math.sin(a2)
    sum_b += (
        -2235 * math.sin(lp) + 382 * math.sin(a3) + 175 * math.sin(a1 - f)
        + 175 * math.sin(a1 + f) + 127 * math.sin(lp - mp) - 115 * math.sin(lp + mp)
    )

    longitude = normalize_degrees(mean_longitude + sum_l / 1_000_000)
    latitude = sum_b / 1_000_000
    distance_km = 385000.56 + sum_r / 1000
    return longitude, latitude, distance_km


def moon_ra_dec_j2000(moment: datetime) -> tuple[float, float, float]:
    """Moon's geocentric RA/Dec expressed in the J2000 frame, plus distance in km.

    The series gives coordinates of date; we turn them into apparent equatorial
    coordinates of date, then rotate back to J2000 so the Moon goes through the same
    observer pipeline as everything else (which re-applies the identical rotation).
    """
    longitude, latitude, distance_km = moon_geocentric(moment)
    frame = sky_frame(moment)
    apparent_longitude = longitude + frame.delta_psi_deg
    lon = math.radians(apparent_longitude)
    lat = math.radians(latitude)
    ecliptic = (math.cos(lat) * math.cos(lon), math.cos(lat) * math.sin(lon), math.sin(lat))
    equatorial_of_date = ecliptic_to_equatorial(ecliptic, frame.true_obliquity_deg)
    ra, dec = vector_to_radec(matvec(frame.true_of_date_to_j2000, equatorial_of_date))
    return ra, dec, distance_km


def moon_phase(moment: datetime) -> dict:
    """Phase angle, illuminated fraction, waxing/waning and V magnitude of the Moon."""
    ra, dec, distance_km = moon_ra_dec_j2000(moment)
    moon = tuple(c * distance_km for c in radec_to_vector(ra, dec))
    sun = tuple(c * AU_KM for c in ecliptic_to_equatorial(sun_geocentric_ecliptic_au(moment)))
    moon_to_sun = _sub(sun, moon)  # type: ignore[arg-type]
    moon_to_earth = (-moon[0], -moon[1], -moon[2])
    phase_angle = _angle_between_deg(moon_to_sun, moon_to_earth)
    illuminated = (1 + math.cos(math.radians(phase_angle))) / 2

    longitude, _, _ = moon_geocentric(moment)
    sun_ecl = sun_geocentric_ecliptic_au(moment)
    sun_longitude = math.degrees(math.atan2(sun_ecl[1], sun_ecl[0]))
    waxing = normalize_degrees(longitude - sun_longitude) < 180.0

    # Allen's lunar phase law, plus distance scaling relative to the mean distance.
    magnitude = (
        -12.73
        + 0.026 * phase_angle
        + 4e-9 * phase_angle ** 4
        + 5 * math.log10(distance_km / 384400.0)
    )
    if illuminated > 0.97:
        name = "Full Moon"
    elif illuminated < 0.03:
        name = "New Moon"
    elif abs(illuminated - 0.5) < 0.04:
        name = "First quarter" if waxing else "Last quarter"
    elif illuminated < 0.5:
        name = "Waxing crescent" if waxing else "Waning crescent"
    else:
        name = "Waxing gibbous" if waxing else "Waning gibbous"
    return {
        "phase_angle_deg": phase_angle,
        "illuminated_fraction": illuminated,
        "waxing": waxing,
        "phase_name": name,
        "magnitude": magnitude,
        "distance_km": distance_km,
    }


def _moon_object(moment: datetime) -> SkyObject:
    ra_deg, dec_deg, distance_km = moon_ra_dec_j2000(moment)
    phase = moon_phase(moment)
    return SkyObject(
        object_id="moon",
        name="Moon",
        object_type="moon",
        ra_deg=ra_deg,
        dec_deg=dec_deg,
        magnitude=round(phase["magnitude"], 2),
        description=(
            f"{phase['phase_name']}, {phase['illuminated_fraction'] * 100:.0f}% illuminated, "
            f"{distance_km:,.0f} km away."
        ),
        source=MOON_ALGORITHM_SOURCE,
        source_url="",
        catalog_id="moon-meeus-47",
        dynamic=True,
        distance_km=distance_km,
        details={
            "phase_name": phase["phase_name"],
            "illuminated_fraction": round(phase["illuminated_fraction"], 3),
            "phase_angle_deg": round(phase["phase_angle_deg"], 2),
            "waxing": phase["waxing"],
        },
    )
