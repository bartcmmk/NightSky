from __future__ import annotations

from abc import ABC, abstractmethod

from .astronomy import clamp, normalize_degrees
from .models import AlignmentState, MountCommand, SkyObject


class MountController(ABC):
    @abstractmethod
    def command_for(
        self,
        target: SkyObject,
        altitude_deg: float,
        azimuth_deg: float,
        alignment: AlignmentState,
    ) -> MountCommand:
        raise NotImplementedError

    @abstractmethod
    def slew(self, command: MountCommand) -> MountCommand:
        raise NotImplementedError


class DummyMountController(MountController):
    """A no-hardware mount controller used while the tripod is still imaginary."""

    def __init__(self) -> None:
        self.last_command: MountCommand | None = None

    def command_for(
        self,
        target: SkyObject,
        altitude_deg: float,
        azimuth_deg: float,
        alignment: AlignmentState,
    ) -> MountCommand:
        motor_azimuth = normalize_degrees(azimuth_deg - alignment.yaw_offset_deg)
        motor_altitude = altitude_deg - alignment.pitch_offset_deg
        reachable = 0.0 <= motor_altitude <= 90.0

        if target.object_type == "sun":
            return MountCommand(
                target_id=target.object_id,
                target_name=target.name,
                azimuth_motor_deg=motor_azimuth,
                altitude_motor_deg=clamp(motor_altitude, 0.0, 90.0),
                roll_correction_deg=-alignment.roll_offset_deg,
                reachable=False,
                message=(
                    "Blocked for safety: pointing a camera at the Sun without a certified "
                    "solar filter can destroy the sensor (and eyes at the viewfinder)."
                ),
            )
        if altitude_deg < 0:
            message = "Target is below the horizon for this observer and time."
        elif not reachable:
            message = "Target is visible, but outside the simulated mount altitude range."
        else:
            message = "Simulated command ready. No hardware was moved."

        return MountCommand(
            target_id=target.object_id,
            target_name=target.name,
            azimuth_motor_deg=motor_azimuth,
            altitude_motor_deg=clamp(motor_altitude, 0.0, 90.0),
            roll_correction_deg=-alignment.roll_offset_deg,
            reachable=reachable and altitude_deg >= 0.0,
            message=message,
        )

    def slew(self, command: MountCommand) -> MountCommand:
        self.last_command = command
        return command
