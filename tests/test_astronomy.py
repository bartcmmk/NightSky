from __future__ import annotations

import unittest
from datetime import datetime, timezone

from nightsky_tool.astronomy import (
    julian_date,
    normalize_degrees,
    parse_observation_datetime,
    ra_dec_to_alt_az,
)
from nightsky_tool.models import ObserverLocation


class AstronomyTests(unittest.TestCase):
    def test_julian_date_j2000(self) -> None:
        moment = datetime(2000, 1, 1, 12, 0, tzinfo=timezone.utc)
        self.assertAlmostEqual(julian_date(moment), 2451545.0, places=5)

    def test_normalize_degrees(self) -> None:
        self.assertEqual(normalize_degrees(370), 10)
        self.assertEqual(normalize_degrees(-10), 350)

    def test_parse_observation_datetime_uses_local_offset(self) -> None:
        moment = parse_observation_datetime("2026-05-29T21:30", timezone_offset_minutes=120)
        self.assertEqual(moment, datetime(2026, 5, 29, 19, 30, tzinfo=timezone.utc))

    def test_parse_observation_datetime_preserves_explicit_utc(self) -> None:
        moment = parse_observation_datetime("2026-05-29T21:30:00Z", timezone_offset_minutes=120)
        self.assertEqual(moment, datetime(2026, 5, 29, 21, 30, tzinfo=timezone.utc))

    def test_ra_dec_to_alt_az_returns_reasonable_ranges(self) -> None:
        location = ObserverLocation(latitude_deg=52.3676, longitude_deg=4.9041)
        moment = datetime(2026, 1, 1, 22, 0, tzinfo=timezone.utc)
        altitude, azimuth = ra_dec_to_alt_az(
            ra_deg=37.9546,
            dec_deg=89.2641,
            location=location,
            moment=moment,
        )
        self.assertGreaterEqual(altitude, -90)
        self.assertLessEqual(altitude, 90)
        self.assertGreaterEqual(azimuth, 0)
        self.assertLess(azimuth, 360)


if __name__ == "__main__":
    unittest.main()
