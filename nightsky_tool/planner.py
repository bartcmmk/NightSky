from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from .astronomy import angular_distance_alt_az, ra_dec_to_alt_az, refraction_deg
from .catalog import SkyCatalog
from .models import AlignmentState, ObservedObject, ObserverLocation
from .mount import DummyMountController, MountController
from .solar_system import SolarSystemEphemeris, sun_object
from .visibility import (
    effective_visibility_magnitude,
    twilight_limiting_magnitude_cap,
    twilight_phase,
)


@dataclass(frozen=True)
class SkyConditions:
    sun_altitude_deg: float
    phase: str
    twilight_limit: float
    user_limit: float

    @property
    def effective_limit(self) -> float:
        return min(self.user_limit, self.twilight_limit)

    def to_dict(self) -> dict:
        return {
            "sun_altitude_deg": round(self.sun_altitude_deg, 2),
            "phase": self.phase,
            "twilight_limiting_magnitude": round(self.twilight_limit, 2),
            "user_limiting_magnitude": round(self.user_limit, 2),
            "effective_limiting_magnitude": round(self.effective_limit, 2),
            "limited_by_twilight": self.twilight_limit < self.user_limit,
        }


def position_of(sky_object, location: ObserverLocation, moment: datetime) -> tuple[float, float, float]:
    """Return (apparent altitude incl. refraction, azimuth, true altitude) for any object."""
    true_altitude, azimuth = ra_dec_to_alt_az(
        sky_object.ra_deg,
        sky_object.dec_deg,
        location=location,
        moment=moment,
        distance_km=sky_object.distance_km,
        # The Moon moves with Earth around the Sun, so annual aberration does not apply.
        aberration=sky_object.object_type != "moon",
        refraction=False,
        pm_ra_mas_yr=sky_object.pm_ra_mas_yr,
        pm_dec_mas_yr=sky_object.pm_dec_mas_yr,
    )
    return true_altitude + refraction_deg(true_altitude), azimuth, true_altitude


class SkyPlanner:
    def __init__(
        self,
        catalog: SkyCatalog | None = None,
        mount: MountController | None = None,
        ephemeris: SolarSystemEphemeris | None = None,
    ) -> None:
        self.catalog = catalog or SkyCatalog.bundled_real()
        self.mount = mount or DummyMountController()
        self.ephemeris = ephemeris or SolarSystemEphemeris()

    def objects_for(self, moment: datetime) -> list:
        return self.catalog.all() + self.ephemeris.objects_at(moment)

    def object_for(self, object_id: str, moment: datetime):
        static_object = self.catalog.get(object_id)
        if static_object is not None:
            return static_object
        for item in self.ephemeris.objects_at(moment):
            if item.object_id == object_id:
                return item
        return None

    def sky_conditions(
        self,
        location: ObserverLocation,
        moment: datetime,
        limiting_magnitude: float = 6.0,
    ) -> SkyConditions:
        sun_altitude, _, _ = position_of(sun_object(moment), location, moment)
        return SkyConditions(
            sun_altitude_deg=sun_altitude,
            phase=twilight_phase(sun_altitude),
            twilight_limit=twilight_limiting_magnitude_cap(sun_altitude),
            user_limit=limiting_magnitude,
        )

    def observe_all(
        self,
        location: ObserverLocation,
        moment: datetime,
        alignment: AlignmentState,
        limiting_magnitude: float = 6.0,
    ) -> list[ObservedObject]:
        conditions = self.sky_conditions(location, moment, limiting_magnitude)
        observed = [
            self.observe_object(
                item,
                location=location,
                moment=moment,
                alignment=alignment,
                limiting_magnitude=limiting_magnitude,
                conditions=conditions,
            )
            for item in self.objects_for(moment)
        ]
        return sorted(
            observed,
            key=lambda item: (
                not item.detectable,
                not item.visible,
                item.sky_object.magnitude,
                item.sky_object.name,
            ),
        )

    def observe_object(
        self,
        object_or_id,
        location: ObserverLocation,
        moment: datetime,
        alignment: AlignmentState,
        limiting_magnitude: float = 6.0,
        conditions: SkyConditions | None = None,
    ) -> ObservedObject:
        if conditions is None:
            conditions = self.sky_conditions(location, moment, limiting_magnitude)
        sky_object = (
            self.object_for(object_or_id, moment)
            if isinstance(object_or_id, str)
            else object_or_id
        )
        if sky_object is None:
            raise KeyError(f"Unknown sky object: {object_or_id}")

        altitude_deg, azimuth_deg, true_altitude_deg = position_of(sky_object, location, moment)
        command = self.mount.command_for(
            target=sky_object,
            altitude_deg=altitude_deg,
            azimuth_deg=azimuth_deg,
            alignment=alignment,
        )
        effective_magnitude = effective_visibility_magnitude(sky_object)
        visibility_margin = conditions.effective_limit - effective_magnitude
        detectable = altitude_deg >= 0.0 and visibility_margin >= 0.0
        return ObservedObject(
            sky_object=sky_object,
            observation_time=moment,
            altitude_deg=altitude_deg,
            azimuth_deg=azimuth_deg,
            visible=altitude_deg >= 0.0,
            mount_command=command,
            detectable=detectable,
            effective_magnitude=effective_magnitude,
            visibility_margin=visibility_margin,
            true_altitude_deg=true_altitude_deg,
        )

    def slew_to(
        self,
        object_id: str,
        location: ObserverLocation,
        moment: datetime,
        alignment: AlignmentState,
        limiting_magnitude: float = 6.0,
    ) -> ObservedObject:
        observed = self.observe_object(
            object_id,
            location=location,
            moment=moment,
            alignment=alignment,
            limiting_magnitude=limiting_magnitude,
        )
        self.mount.slew(observed.mount_command)
        return observed

    def objects_near_direction(
        self,
        location: ObserverLocation,
        moment: datetime,
        alignment: AlignmentState,
        camera_altitude_deg: float,
        camera_azimuth_deg: float,
        field_of_view_deg: float,
        limiting_magnitude: float = 6.0,
    ) -> list[dict]:
        half_angle = max(0.1, field_of_view_deg / 2.0)
        observed = self.observe_all(
            location=location,
            moment=moment,
            alignment=alignment,
            limiting_magnitude=limiting_magnitude,
        )
        matches = []
        for item in observed:
            distance = angular_distance_alt_az(
                camera_altitude_deg,
                camera_azimuth_deg,
                item.altitude_deg,
                item.azimuth_deg,
            )
            if distance <= half_angle:
                payload = item.to_dict()
                payload["angular_distance_deg"] = round(distance, 3)
                matches.append(payload)

        return sorted(
            matches,
            key=lambda item: (
                not item["detectable"],
                item["angular_distance_deg"],
                item["magnitude"],
            ),
        )
