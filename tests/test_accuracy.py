"""Accuracy tests against worked examples from Meeus, "Astronomical Algorithms" (2nd ed.)."""

from __future__ import annotations

import math
import unittest
from datetime import datetime, timedelta, timezone

from nightsky_tool.astronomy import (
    DELTA_T_SECONDS,
    apparent_place,
    matvec,
    nutation,
    precession_matrix,
    radec_to_vector,
    refraction_deg,
    vector_to_radec,
)
from nightsky_tool.catalog import SkyCatalog
from nightsky_tool.models import AlignmentState, ObserverLocation
from nightsky_tool.planner import SkyPlanner
from nightsky_tool.solar_system import moon_geocentric, moon_ra_dec_j2000, moon_phase
from nightsky_tool.visibility import twilight_limiting_magnitude_cap, twilight_phase


def utc_for_tt(year, month, day, hour=0, minute=0, second=0.0) -> datetime:
    """UTC moment whose Terrestrial Time equals the given TT calendar time."""
    tt = datetime(year, month, day, hour, minute, tzinfo=timezone.utc) + timedelta(seconds=second)
    return tt - timedelta(seconds=DELTA_T_SECONDS)


class PrecessionNutationTests(unittest.TestCase):
    def test_precession_meeus_example_21b(self) -> None:
        # theta Persei; Meeus' starting values already include proper motion to 2028.
        ra0 = 41.054063
        dec0 = 49.227750
        t = (2462088.69 - 2451545.0) / 36525
        ra, dec = vector_to_radec(matvec(precession_matrix(t), radec_to_vector(ra0, dec0)))
        self.assertAlmostEqual(ra, 41.547214, places=4)
        self.assertAlmostEqual(dec, 49.348483, places=4)

    def test_nutation_meeus_example_22a(self) -> None:
        t = (2446895.5 - 2451545.0) / 36525  # 1987 April 10, 0h TD
        delta_psi, mean_eps, true_eps = nutation(t)
        self.assertAlmostEqual(delta_psi * 3600, -3.788, delta=0.5)
        self.assertAlmostEqual(mean_eps, 23.440946, places=5)
        self.assertAlmostEqual((true_eps - mean_eps) * 3600, 9.443, delta=0.5)


class MoonTests(unittest.TestCase):
    def test_moon_meeus_example_47a(self) -> None:
        moment = utc_for_tt(1992, 4, 12)
        longitude, latitude, distance = moon_geocentric(moment)
        self.assertAlmostEqual(longitude, 133.162655, places=4)
        self.assertAlmostEqual(latitude, -3.229126, places=4)
        self.assertAlmostEqual(distance, 368409.7, delta=1.0)

        ra_j2000, dec_j2000, _ = moon_ra_dec_j2000(moment)
        ra, dec = apparent_place(ra_j2000, dec_j2000, moment, aberration=False)
        self.assertAlmostEqual(ra, 134.688470, delta=0.001)
        self.assertAlmostEqual(dec, 13.768368, delta=0.001)

    def test_moon_brightness_follows_phase(self) -> None:
        # 2026-12-24 ~01:28 UTC is full moon, 2026-12-09 ~00:52 UTC is new moon.
        full = moon_phase(datetime(2026, 12, 24, 1, 0, tzinfo=timezone.utc))
        new = moon_phase(datetime(2026, 12, 9, 1, 0, tzinfo=timezone.utc))
        self.assertGreater(full["illuminated_fraction"], 0.97)
        self.assertLess(new["illuminated_fraction"], 0.03)
        self.assertLess(full["magnitude"], -12.0)
        self.assertGreater(new["magnitude"], full["magnitude"] + 5)


class RefractionAndTwilightTests(unittest.TestCase):
    def test_refraction(self) -> None:
        self.assertAlmostEqual(refraction_deg(45.0), 1.0 / 60.0, delta=0.002)
        self.assertLess(refraction_deg(89.9), 0.001)
        self.assertGreater(refraction_deg(0.0), 0.45)
        self.assertEqual(refraction_deg(-10.0), 0.0)

    def test_twilight(self) -> None:
        self.assertEqual(twilight_phase(10), "day")
        self.assertEqual(twilight_phase(-3), "civil twilight")
        self.assertEqual(twilight_phase(-9), "nautical twilight")
        self.assertEqual(twilight_phase(-15), "astronomical twilight")
        self.assertEqual(twilight_phase(-30), "night")
        self.assertLess(twilight_limiting_magnitude_cap(5), 0)
        self.assertGreater(twilight_limiting_magnitude_cap(-20), 6.5)


class PlannerSafetyTests(unittest.TestCase):
    def test_sun_slew_is_blocked_and_daylight_hides_stars(self) -> None:
        planner = SkyPlanner(catalog=SkyCatalog.bundled_real())
        location = ObserverLocation(latitude_deg=52.0, longitude_deg=5.0)
        noon = datetime(2026, 6, 21, 11, 40, tzinfo=timezone.utc)
        sun = planner.observe_object("sun", location, noon, AlignmentState())
        self.assertGreater(sun.altitude_deg, 55)
        self.assertFalse(sun.mount_command.reachable)

        vega = next(item for item in planner.catalog.all() if item.name == "Vega")
        observed_vega = planner.observe_object(vega, location, noon, AlignmentState())
        self.assertFalse(observed_vega.detectable)

    def test_pleiades_present(self) -> None:
        names = {item.name for item in SkyCatalog.bundled_real().all()}
        self.assertIn("Pleiades", names)


if __name__ == "__main__":
    unittest.main()
