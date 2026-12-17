"""Time and coordinate math.

Pipeline for turning a catalog position into where to point the camera:

    J2000 RA/Dec (catalog, epoch 2000)
      -> proper motion to the observation date          (stars)
      -> annual aberration                               (everything except the Moon)
      -> precession + nutation to the true equator of date
      -> topocentric parallax                            (objects with a distance: Moon, planets, Sun)
      -> hour angle from apparent sidereal time -> altitude/azimuth
      -> atmospheric refraction                          (lifts objects near the horizon)

Formulas follow Jean Meeus, "Astronomical Algorithms" (2nd ed.): ch. 12 (sidereal time),
21 (precession, IAU 1976), 22 (nutation, low-precision series), 23 (aberration),
13 (alt/az), 16 (refraction, Saemundsson) and 40 (parallax).
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from functools import lru_cache

from .models import ObserverLocation

# TT - UTC. ΔT was ~69.1 s in 2024-2026 and changes by well under 1 s per year;
# 1 s of error moves the Moon by only ~0.5 arcsec.
DELTA_T_SECONDS = 69.2
EARTH_EQUATORIAL_RADIUS_KM = 6378.14
AU_KM = 149_597_870.7
SPEED_OF_LIGHT_AU_PER_DAY = 173.144_632_674
ARCSEC = 1.0 / 3600.0
J2000_OBLIQUITY_DEG = 23.4392911

Vector = tuple[float, float, float]
Matrix = tuple[Vector, Vector, Vector]


def normalize_degrees(value: float) -> float:
    return value % 360.0


def clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, value))


def parse_utc_datetime(value: str | None) -> datetime:
    return parse_observation_datetime(value)


def parse_observation_datetime(
    value: str | None,
    timezone_offset_minutes: int | None = None,
) -> datetime:
    if not value:
        return datetime.now(timezone.utc)

    cleaned = value.strip()
    if cleaned.endswith("Z"):
        cleaned = cleaned[:-1] + "+00:00"

    parsed = datetime.fromisoformat(cleaned)
    if parsed.tzinfo is None:
        offset = timezone_offset_minutes if timezone_offset_minutes is not None else 0
        local_timezone = timezone(timedelta(minutes=offset))
        return parsed.replace(tzinfo=local_timezone).astimezone(timezone.utc)
    return parsed.astimezone(timezone.utc)


def julian_date(moment: datetime) -> float:
    moment = moment.astimezone(timezone.utc)
    year = moment.year
    month = moment.month
    day = moment.day

    day_fraction = (
        moment.hour
        + moment.minute / 60.0
        + moment.second / 3600.0
        + moment.microsecond / 3_600_000_000.0
    ) / 24.0

    if month <= 2:
        year -= 1
        month += 12

    a = math.floor(year / 100)
    b = 2 - a + math.floor(a / 4)

    return (
        math.floor(365.25 * (year + 4716))
        + math.floor(30.6001 * (month + 1))
        + day
        + day_fraction
        + b
        - 1524.5
    )


def julian_ephemeris_date(moment: datetime) -> float:
    """Julian date in Terrestrial Time, the time scale ephemerides are computed in."""
    return julian_date(moment) + DELTA_T_SECONDS / 86400.0


def julian_centuries_tt(moment: datetime) -> float:
    return (julian_ephemeris_date(moment) - 2451545.0) / 36525.0


def greenwich_sidereal_time_deg(moment: datetime) -> float:
    """Greenwich *mean* sidereal time (Meeus 12.4)."""
    jd = julian_date(moment)
    t = (jd - 2451545.0) / 36525.0
    gmst = (
        280.46061837
        + 360.98564736629 * (jd - 2451545.0)
        + 0.000387933 * t * t
        - (t * t * t) / 38710000.0
    )
    return normalize_degrees(gmst)


def apparent_greenwich_sidereal_time_deg(moment: datetime) -> float:
    """Greenwich *apparent* sidereal time: mean time corrected for nutation."""
    frame = sky_frame(moment)
    return frame.gast_deg


def local_sidereal_time_deg(moment: datetime, longitude_deg: float) -> float:
    return normalize_degrees(apparent_greenwich_sidereal_time_deg(moment) + longitude_deg)


# --------------------------------------------------------------------------------------
# Small vector / matrix helpers (kept dependency-free on purpose).
# --------------------------------------------------------------------------------------


def _rot1(angle_rad: float) -> Matrix:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return ((1.0, 0.0, 0.0), (0.0, c, s), (0.0, -s, c))


def _rot2(angle_rad: float) -> Matrix:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return ((c, 0.0, -s), (0.0, 1.0, 0.0), (s, 0.0, c))


def _rot3(angle_rad: float) -> Matrix:
    c, s = math.cos(angle_rad), math.sin(angle_rad)
    return ((c, s, 0.0), (-s, c, 0.0), (0.0, 0.0, 1.0))


def _matmul(a: Matrix, b: Matrix) -> Matrix:
    return tuple(
        tuple(sum(a[i][k] * b[k][j] for k in range(3)) for j in range(3)) for i in range(3)
    )  # type: ignore[return-value]


def matvec(m: Matrix, v: Vector) -> Vector:
    return (
        m[0][0] * v[0] + m[0][1] * v[1] + m[0][2] * v[2],
        m[1][0] * v[0] + m[1][1] * v[1] + m[1][2] * v[2],
        m[2][0] * v[0] + m[2][1] * v[1] + m[2][2] * v[2],
    )


def transpose(m: Matrix) -> Matrix:
    return tuple(tuple(m[j][i] for j in range(3)) for i in range(3))  # type: ignore[return-value]


def radec_to_vector(ra_deg: float, dec_deg: float) -> Vector:
    ra = math.radians(ra_deg)
    dec = math.radians(dec_deg)
    return (math.cos(dec) * math.cos(ra), math.cos(dec) * math.sin(ra), math.sin(dec))


def vector_to_radec(vector: Vector) -> tuple[float, float]:
    x, y, z = vector
    radius = math.sqrt(x * x + y * y + z * z)
    ra_deg = normalize_degrees(math.degrees(math.atan2(y, x)))
    dec_deg = math.degrees(math.asin(clamp(z / radius, -1.0, 1.0)))
    return ra_deg, dec_deg


def ecliptic_to_equatorial(vector: Vector, obliquity_deg: float = J2000_OBLIQUITY_DEG) -> Vector:
    eps = math.radians(obliquity_deg)
    x, y, z = vector
    return (
        x,
        math.cos(eps) * y - math.sin(eps) * z,
        math.sin(eps) * y + math.cos(eps) * z,
    )


# --------------------------------------------------------------------------------------
# Precession, nutation, aberration.
# --------------------------------------------------------------------------------------


def precession_matrix(t_centuries: float) -> Matrix:
    """J2000 mean equator -> mean equator of date (IAU 1976, Meeus 21.3)."""
    t = t_centuries
    zeta = (2306.2181 * t + 0.30188 * t * t + 0.017998 * t ** 3) * ARCSEC
    z = (2306.2181 * t + 1.09468 * t * t + 0.018203 * t ** 3) * ARCSEC
    theta = (2004.3109 * t - 0.42665 * t * t - 0.041833 * t ** 3) * ARCSEC
    return _matmul(
        _rot3(-math.radians(z)),
        _matmul(_rot2(math.radians(theta)), _rot3(-math.radians(zeta))),
    )


def nutation(t_centuries: float) -> tuple[float, float, float]:
    """Return (nutation in longitude, mean obliquity, true obliquity) in degrees.

    Low-precision series from Meeus ch. 22, accurate to ~0.5 arcsec.
    """
    t = t_centuries
    omega = math.radians(125.04452 - 1934.136261 * t)
    sun_mean_longitude = math.radians(280.4665 + 36000.7698 * t)
    moon_mean_longitude = math.radians(218.3165 + 481267.8813 * t)
    delta_psi = (
        -17.20 * math.sin(omega)
        - 1.32 * math.sin(2 * sun_mean_longitude)
        - 0.23 * math.sin(2 * moon_mean_longitude)
        + 0.21 * math.sin(2 * omega)
    ) * ARCSEC
    delta_eps = (
        9.20 * math.cos(omega)
        + 0.57 * math.cos(2 * sun_mean_longitude)
        + 0.10 * math.cos(2 * moon_mean_longitude)
        - 0.09 * math.cos(2 * omega)
    ) * ARCSEC
    mean_obliquity = (
        23.0
        + 26.0 / 60.0
        + (21.448 - 46.8150 * t - 0.00059 * t * t + 0.001813 * t ** 3) / 3600.0
    )
    return delta_psi, mean_obliquity, mean_obliquity + delta_eps


def earth_velocity_over_c(t_centuries: float) -> Vector:
    """Earth's orbital velocity divided by the speed of light, J2000 equatorial frame.

    Built from the Sun's true longitude (Meeus ch. 25 low precision) so that adding it
    to a unit direction reproduces the annual aberration of Meeus 23.2 (~20.5").
    """
    t = t_centuries
    mean_longitude = 280.46646 + 36000.76983 * t
    mean_anomaly = math.radians(357.52911 + 35999.05029 * t)
    center = (
        (1.914602 - 0.004817 * t) * math.sin(mean_anomaly)
        + 0.019993 * math.sin(2 * mean_anomaly)
        + 0.000289 * math.sin(3 * mean_anomaly)
    )
    sun_longitude = math.radians(mean_longitude + center)
    eccentricity = 0.016708634 - 0.000042037 * t
    perihelion = math.radians(102.93735 + 1.71946 * t)
    kappa = math.radians(20.49552 * ARCSEC)
    ecliptic = (
        kappa * (math.sin(sun_longitude) - eccentricity * math.sin(perihelion)),
        kappa * (-math.cos(sun_longitude) + eccentricity * math.cos(perihelion)),
        0.0,
    )
    return ecliptic_to_equatorial(ecliptic)


@dataclass(frozen=True)
class SkyFrame:
    """Everything about the sky orientation that depends only on the moment."""

    t_centuries: float
    j2000_to_true_of_date: Matrix
    true_of_date_to_j2000: Matrix
    gast_deg: float
    delta_psi_deg: float
    true_obliquity_deg: float
    earth_velocity_over_c: Vector
    years_since_j2000: float


@lru_cache(maxsize=128)
def _sky_frame_for_timestamp(timestamp: float) -> SkyFrame:
    moment = datetime.fromtimestamp(timestamp, tz=timezone.utc)
    t = julian_centuries_tt(moment)
    delta_psi, mean_obliquity, true_obliquity = nutation(t)
    nutation_matrix = _matmul(
        _rot1(-math.radians(true_obliquity)),
        _matmul(_rot3(-math.radians(delta_psi)), _rot1(math.radians(mean_obliquity))),
    )
    combined = _matmul(nutation_matrix, precession_matrix(t))
    gast = normalize_degrees(
        greenwich_sidereal_time_deg(moment)
        + delta_psi * math.cos(math.radians(true_obliquity))
    )
    return SkyFrame(
        t_centuries=t,
        j2000_to_true_of_date=combined,
        true_of_date_to_j2000=transpose(combined),
        gast_deg=gast,
        delta_psi_deg=delta_psi,
        true_obliquity_deg=true_obliquity,
        earth_velocity_over_c=earth_velocity_over_c(t),
        years_since_j2000=t * 100.0,
    )


def sky_frame(moment: datetime) -> SkyFrame:
    return _sky_frame_for_timestamp(moment.timestamp())


def apply_proper_motion(
    ra_deg: float,
    dec_deg: float,
    pm_ra_mas_yr: float,
    pm_dec_mas_yr: float,
    years: float,
) -> tuple[float, float]:
    """Move a J2000-epoch star position by its proper motion (RA rate includes cos dec)."""
    if not pm_ra_mas_yr and not pm_dec_mas_yr:
        return ra_deg, dec_deg
    cos_dec = max(1e-6, math.cos(math.radians(dec_deg)))
    ra = ra_deg + pm_ra_mas_yr * years / 3_600_000.0 / cos_dec
    dec = dec_deg + pm_dec_mas_yr * years / 3_600_000.0
    return normalize_degrees(ra), clamp(dec, -90.0, 90.0)


def apparent_place(
    ra_deg: float,
    dec_deg: float,
    moment: datetime,
    aberration: bool = True,
) -> tuple[float, float]:
    """J2000 RA/Dec -> apparent geocentric RA/Dec of date (true equator and equinox)."""
    frame = sky_frame(moment)
    vector = radec_to_vector(ra_deg, dec_deg)
    if aberration:
        v = frame.earth_velocity_over_c
        vector = (vector[0] + v[0], vector[1] + v[1], vector[2] + v[2])
    return vector_to_radec(matvec(frame.j2000_to_true_of_date, vector))


# --------------------------------------------------------------------------------------
# Observer-dependent corrections.
# --------------------------------------------------------------------------------------


def topocentric_place(
    ra_deg: float,
    dec_deg: float,
    distance_km: float,
    location: ObserverLocation,
    moment: datetime,
) -> tuple[float, float]:
    """Correct an apparent geocentric RA/Dec of date for the observer's position (Meeus 40)."""
    if distance_km <= 0:
        return ra_deg, dec_deg
    latitude = math.radians(location.latitude_deg)
    u = math.atan(0.99664719 * math.tan(latitude))
    height = location.elevation_m / (EARTH_EQUATORIAL_RADIUS_KM * 1000.0)
    rho_sin = 0.99664719 * math.sin(u) + height * math.sin(latitude)
    rho_cos = math.cos(u) + height * math.cos(latitude)
    sin_parallax = EARTH_EQUATORIAL_RADIUS_KM / distance_km

    hour_angle = math.radians(
        normalize_degrees(sky_frame(moment).gast_deg + location.longitude_deg - ra_deg)
    )
    dec = math.radians(dec_deg)
    denominator = math.cos(dec) - rho_cos * sin_parallax * math.cos(hour_angle)
    delta_ra = math.atan2(-rho_cos * sin_parallax * math.sin(hour_angle), denominator)
    topo_dec = math.atan2(
        (math.sin(dec) - rho_sin * sin_parallax) * math.cos(delta_ra),
        denominator,
    )
    return normalize_degrees(ra_deg + math.degrees(delta_ra)), math.degrees(topo_dec)


def equatorial_to_horizontal(
    ra_deg: float,
    dec_deg: float,
    location: ObserverLocation,
    moment: datetime,
) -> tuple[float, float]:
    """Apparent RA/Dec of date -> (true altitude, azimuth from north through east)."""
    latitude_rad = math.radians(location.latitude_deg)
    dec_rad = math.radians(dec_deg)
    hour_angle_rad = math.radians(
        normalize_degrees(sky_frame(moment).gast_deg + location.longitude_deg - ra_deg)
    )

    sin_altitude = (
        math.sin(dec_rad) * math.sin(latitude_rad)
        + math.cos(dec_rad) * math.cos(latitude_rad) * math.cos(hour_angle_rad)
    )
    altitude_rad = math.asin(clamp(sin_altitude, -1.0, 1.0))
    azimuth_rad = math.atan2(
        -math.cos(dec_rad) * math.sin(hour_angle_rad),
        math.sin(dec_rad) * math.cos(latitude_rad)
        - math.cos(dec_rad) * math.sin(latitude_rad) * math.cos(hour_angle_rad),
    )
    return math.degrees(altitude_rad), normalize_degrees(math.degrees(azimuth_rad))


def refraction_deg(true_altitude_deg: float) -> float:
    """Atmospheric refraction for 10 °C and 1010 hPa (Saemundsson, Meeus 16.4).

    About 0.57 deg at the horizon, 0.03 deg at 30 deg altitude, 0 at the zenith.
    Not applied far below the horizon, where the formula is meaningless.
    """
    h = true_altitude_deg
    if h < -1.9:
        return 0.0
    refraction_arcmin = 1.02 / math.tan(math.radians(h + 10.3 / (h + 5.11)))
    return max(0.0, refraction_arcmin / 60.0)


def ra_dec_to_alt_az(
    ra_deg: float,
    dec_deg: float,
    location: ObserverLocation,
    moment: datetime,
    distance_km: float = 0.0,
    aberration: bool = True,
    refraction: bool = True,
    pm_ra_mas_yr: float = 0.0,
    pm_dec_mas_yr: float = 0.0,
) -> tuple[float, float]:
    """J2000 catalog RA/Dec -> (apparent altitude, azimuth) for camera pointing.

    The altitude includes refraction (what you actually see) unless refraction=False.
    """
    frame = sky_frame(moment)
    ra, dec = apply_proper_motion(
        ra_deg, dec_deg, pm_ra_mas_yr, pm_dec_mas_yr, frame.years_since_j2000
    )
    ra, dec = apparent_place(ra, dec, moment, aberration=aberration)
    ra, dec = topocentric_place(ra, dec, distance_km, location, moment)
    altitude, azimuth = equatorial_to_horizontal(ra, dec, location, moment)
    if refraction:
        altitude += refraction_deg(altitude)
    return altitude, azimuth


def angular_distance_alt_az(
    altitude_a_deg: float,
    azimuth_a_deg: float,
    altitude_b_deg: float,
    azimuth_b_deg: float,
) -> float:
    alt_a = math.radians(altitude_a_deg)
    alt_b = math.radians(altitude_b_deg)
    az_delta = math.radians(azimuth_a_deg - azimuth_b_deg)

    cosine_distance = (
        math.sin(alt_a) * math.sin(alt_b)
        + math.cos(alt_a) * math.cos(alt_b) * math.cos(az_delta)
    )
    return math.degrees(math.acos(clamp(cosine_distance, -1.0, 1.0)))
