from __future__ import annotations

import unittest
from datetime import datetime, timezone

from nightsky_tool.catalog import SkyCatalog
from nightsky_tool.models import AlignmentState, ObserverLocation, SkyObject
from nightsky_tool.planner import SkyPlanner


class EmptyEphemeris:
    def objects_at(self, moment):
        return []


class PlannerTests(unittest.TestCase):
    def test_planner_creates_mount_commands(self) -> None:
        catalog = SkyCatalog(
            [
                SkyObject(
                    object_id="test-star",
                    name="Test Star",
                    object_type="star",
                    ra_deg=0,
                    dec_deg=45,
                    magnitude=1,
                )
            ]
        )
        planner = SkyPlanner(catalog=catalog, ephemeris=EmptyEphemeris())
        observed = planner.observe_all(
            location=ObserverLocation(latitude_deg=52.0, longitude_deg=5.0),
            moment=datetime(2026, 1, 1, 22, 0, tzinfo=timezone.utc),
            alignment=AlignmentState(yaw_offset_deg=10, pitch_offset_deg=2),
        )

        self.assertEqual(len(observed), 1)
        self.assertEqual(observed[0].mount_command.target_id, "test-star")
        self.assertGreaterEqual(observed[0].mount_command.azimuth_motor_deg, 0)
        self.assertLess(observed[0].mount_command.azimuth_motor_deg, 360)

    def test_limiting_magnitude_controls_detectability(self) -> None:
        catalog = SkyCatalog(
            [
                SkyObject(
                    object_id="faint-star",
                    name="Faint Star",
                    object_type="star",
                    ra_deg=0,
                    dec_deg=52,
                    magnitude=6.2,
                )
            ]
        )
        planner = SkyPlanner(catalog=catalog, ephemeris=EmptyEphemeris())
        observed = planner.observe_all(
            location=ObserverLocation(latitude_deg=52.0, longitude_deg=5.0),
            moment=datetime(2026, 1, 1, 22, 0, tzinfo=timezone.utc),
            alignment=AlignmentState(),
            limiting_magnitude=3.0,
        )

        self.assertFalse(observed[0].detectable)

    def test_reverse_lookup_finds_nearby_objects(self) -> None:
        catalog = SkyCatalog(
            [
                SkyObject(
                    object_id="near-star",
                    name="Near Star",
                    object_type="star",
                    ra_deg=0,
                    dec_deg=52,
                    magnitude=1,
                )
            ]
        )
        planner = SkyPlanner(catalog=catalog, ephemeris=EmptyEphemeris())
        location = ObserverLocation(latitude_deg=52.0, longitude_deg=5.0)
        moment = datetime(2026, 1, 1, 22, 0, tzinfo=timezone.utc)
        observed = planner.observe_all(
            location=location,
            moment=moment,
            alignment=AlignmentState(),
        )[0]

        matches = planner.objects_near_direction(
            location=location,
            moment=moment,
            alignment=AlignmentState(),
            camera_altitude_deg=observed.altitude_deg,
            camera_azimuth_deg=observed.azimuth_deg,
            field_of_view_deg=8,
        )

        self.assertEqual(matches[0]["id"], "near-star")


if __name__ == "__main__":
    unittest.main()
