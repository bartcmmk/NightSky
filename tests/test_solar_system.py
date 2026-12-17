from __future__ import annotations

import unittest
from datetime import datetime, timezone

from nightsky_tool.solar_system import SolarSystemEphemeris


class SolarSystemTests(unittest.TestCase):
    def test_jupiter_position_is_dynamic(self) -> None:
        ephemeris = SolarSystemEphemeris()
        first = ephemeris.planet_at("jupiter", datetime(2026, 1, 1, tzinfo=timezone.utc))
        second = ephemeris.planet_at("jupiter", datetime(2026, 6, 1, tzinfo=timezone.utc))

        self.assertEqual(first.name, "Jupiter")
        self.assertNotAlmostEqual(first.ra_deg, second.ra_deg, places=2)
        self.assertTrue(first.dynamic)

    def test_moon_is_not_dummy_fixed_data(self) -> None:
        ephemeris = SolarSystemEphemeris()
        moon = ephemeris.moon_at(datetime(2026, 1, 1, tzinfo=timezone.utc))

        self.assertEqual(moon.name, "Moon")
        self.assertTrue(moon.dynamic)
        self.assertGreaterEqual(moon.ra_deg, 0)
        self.assertLess(moon.ra_deg, 360)


if __name__ == "__main__":
    unittest.main()

