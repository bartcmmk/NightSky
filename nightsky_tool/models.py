from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any


@dataclass(frozen=True)
class ObserverLocation:
    latitude_deg: float
    longitude_deg: float
    elevation_m: float = 0.0


@dataclass(frozen=True)
class AlignmentState:
    yaw_offset_deg: float = 0.0
    pitch_offset_deg: float = 0.0
    roll_offset_deg: float = 0.0


@dataclass(frozen=True)
class SkyObject:
    object_id: str
    name: str
    object_type: str
    ra_deg: float
    dec_deg: float
    magnitude: float
    description: str = ""
    source: str = ""
    source_url: str = ""
    catalog_id: str = ""
    dynamic: bool = False
    # Distance from Earth's centre; 0 means "infinitely far" (no parallax correction).
    distance_km: float = 0.0
    # Proper motion in mas/yr (RA component includes cos(dec)); zero for non-stars.
    pm_ra_mas_yr: float = 0.0
    pm_dec_mas_yr: float = 0.0
    # Extra computed facts for display, e.g. phase or illumination.
    details: dict[str, Any] = field(default_factory=dict, compare=False, hash=False)

    @classmethod
    def from_dict(cls, raw: dict[str, Any]) -> "SkyObject":
        return cls(
            object_id=str(raw["id"]),
            name=str(raw["name"]),
            object_type=str(raw["type"]),
            ra_deg=float(raw["ra_deg"]),
            dec_deg=float(raw["dec_deg"]),
            magnitude=float(raw.get("magnitude", 0.0)),
            description=str(raw.get("description", "")),
            source=str(raw.get("source", "")),
            source_url=str(raw.get("source_url", "")),
            catalog_id=str(raw.get("catalog_id", "")),
            dynamic=bool(raw.get("dynamic", False)),
            distance_km=float(raw.get("distance_km", 0.0)),
            pm_ra_mas_yr=float(raw.get("pm_ra_mas_yr", 0.0)),
            pm_dec_mas_yr=float(raw.get("pm_dec_mas_yr", 0.0)),
        )

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.object_id,
            "name": self.name,
            "type": self.object_type,
            "ra_deg": round(self.ra_deg, 6),
            "dec_deg": round(self.dec_deg, 6),
            "magnitude": self.magnitude,
            "description": self.description,
            "source": self.source,
            "source_url": self.source_url,
            "catalog_id": self.catalog_id,
            "dynamic": self.dynamic,
            "distance_km": round(self.distance_km, 1),
            "details": self.details,
        }


@dataclass(frozen=True)
class MountCommand:
    target_id: str
    target_name: str
    azimuth_motor_deg: float
    altitude_motor_deg: float
    roll_correction_deg: float
    reachable: bool
    message: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "target_id": self.target_id,
            "target_name": self.target_name,
            "azimuth_motor_deg": round(self.azimuth_motor_deg, 3),
            "altitude_motor_deg": round(self.altitude_motor_deg, 3),
            "roll_correction_deg": round(self.roll_correction_deg, 3),
            "reachable": self.reachable,
            "message": self.message,
        }


@dataclass(frozen=True)
class ObservedObject:
    sky_object: SkyObject
    observation_time: datetime
    altitude_deg: float
    azimuth_deg: float
    visible: bool
    mount_command: MountCommand
    detectable: bool = True
    effective_magnitude: float = 0.0
    visibility_margin: float = 0.0
    true_altitude_deg: float | None = None

    def to_dict(self) -> dict[str, Any]:
        payload = self.sky_object.to_dict()
        payload.update(
            {
                "altitude_deg": round(self.altitude_deg, 3),
                "azimuth_deg": round(self.azimuth_deg, 3),
                "visible": self.visible,
                "detectable": self.detectable,
                "effective_magnitude": round(self.effective_magnitude, 3),
                "visibility_margin": round(self.visibility_margin, 3),
                "true_altitude_deg": round(
                    self.altitude_deg if self.true_altitude_deg is None else self.true_altitude_deg,
                    3,
                ),
                "observation_time_utc": self.observation_time.isoformat(),
                "mount_command": self.mount_command.to_dict(),
            }
        )
        return payload
