from __future__ import annotations

import json
import mimetypes
from datetime import timedelta, timezone
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, urlparse

from . import __version__
from .astronomy import parse_observation_datetime
from .models import AlignmentState, ObserverLocation
from .planner import SkyPlanner
from .visibility import score_to_limiting_magnitude


STATIC_DIR = Path(__file__).parent / "static"
CONSTELLATIONS_FILE = Path(__file__).parent / "data" / "constellations.json"


def _load_constellations() -> dict[str, Any]:
    if not CONSTELLATIONS_FILE.exists():
        return {"metadata": {}, "constellations": []}
    return json.loads(CONSTELLATIONS_FILE.read_text(encoding="utf-8"))


def _safe_print(message: str) -> None:
    try:
        print(message)
    except OSError:
        pass


def _first(query: dict[str, list[str]], key: str, default: str) -> str:
    values = query.get(key)
    if not values:
        return default
    return values[0]


def _float(query: dict[str, list[str]], key: str, default: float) -> float:
    value = _first(query, key, str(default))
    try:
        return float(value)
    except ValueError:
        return default


def _int(query: dict[str, list[str]], key: str, default: int) -> int:
    value = _first(query, key, str(default))
    try:
        return int(value)
    except ValueError:
        return default


def _limiting_magnitude(query: dict[str, list[str]]) -> float:
    explicit = _first(query, "limiting_magnitude", "")
    if explicit:
        try:
            return float(explicit)
        except ValueError:
            pass
    return score_to_limiting_magnitude(_float(query, "visibility_score", 8.0))


def _request_state(query: dict[str, list[str]]) -> tuple[ObserverLocation, AlignmentState, Any]:
    location = ObserverLocation(
        latitude_deg=_float(query, "lat", 52.3676),
        longitude_deg=_float(query, "lon", 4.9041),
        elevation_m=_float(query, "elevation", 0.0),
    )
    alignment = AlignmentState(
        yaw_offset_deg=_float(query, "yaw", 0.0),
        pitch_offset_deg=_float(query, "pitch", 0.0),
        roll_offset_deg=_float(query, "roll", 0.0),
    )
    moment = parse_observation_datetime(
        _first(query, "time", ""),
        timezone_offset_minutes=_int(query, "timezone_offset_minutes", 0),
    )
    return location, alignment, moment


def _time_payload(query: dict[str, list[str]], moment: Any) -> dict[str, Any]:
    offset_minutes = _int(query, "timezone_offset_minutes", 0)
    local_timezone = timezone(timedelta(minutes=offset_minutes))
    return {
        "utc": moment.isoformat(),
        "local": moment.astimezone(local_timezone).isoformat(),
        "timezone_name": _first(query, "timezone_name", "Local time"),
        "timezone_offset_minutes": offset_minutes,
    }


class NightskyRequestHandler(BaseHTTPRequestHandler):
    planner = SkyPlanner()
    constellations = _load_constellations()

    def do_GET(self) -> None:
        parsed = urlparse(self.path)

        if parsed.path == "/api/objects":
            self._send_objects(parse_qs(parsed.query))
            return
        if parsed.path == "/api/search":
            self._send_search(parse_qs(parsed.query))
            return
        if parsed.path == "/api/reverse":
            self._send_reverse(parse_qs(parsed.query))
            return
        if parsed.path == "/api/constellations":
            # Fixed line figures (star ids); positions come from /api/objects.
            self._send_json(self.constellations)
            return
        if parsed.path == "/api/config":
            self._send_json(
                {
                    "version": __version__,
                    "dummy_data": False,
                    "catalog": self.planner.catalog.metadata,
                }
            )
            return

        if parsed.path == "/":
            self._send_static(STATIC_DIR / "index.html")
            return
        if parsed.path.startswith("/static/"):
            relative = parsed.path.removeprefix("/static/")
            self._send_static(STATIC_DIR / relative)
            return

        self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)

    def do_POST(self) -> None:
        parsed = urlparse(self.path)
        if parsed.path != "/api/slew":
            self._send_json({"error": "Not found"}, status=HTTPStatus.NOT_FOUND)
            return

        length = int(self.headers.get("Content-Length", "0"))
        raw_body = self.rfile.read(length).decode("utf-8") if length else "{}"
        try:
            body = json.loads(raw_body)
        except json.JSONDecodeError:
            self._send_json({"error": "Invalid JSON body"}, status=HTTPStatus.BAD_REQUEST)
            return

        query = {key: [str(value)] for key, value in body.items()}
        location, alignment, moment = _request_state(query)
        limiting_magnitude = _limiting_magnitude(query)
        object_id = str(body.get("id", ""))
        if not object_id:
            self._send_json({"error": "Missing target id"}, status=HTTPStatus.BAD_REQUEST)
            return

        try:
            observed = self.planner.slew_to(
                object_id=object_id,
                location=location,
                moment=moment,
                alignment=alignment,
                limiting_magnitude=limiting_magnitude,
            )
        except KeyError as error:
            self._send_json({"error": str(error)}, status=HTTPStatus.NOT_FOUND)
            return

        self._send_json({"target": observed.to_dict(), "slewed": True})

    def _send_objects(self, query: dict[str, list[str]]) -> None:
        location, alignment, moment = _request_state(query)
        limiting_magnitude = _limiting_magnitude(query)
        objects = self.planner.observe_all(
            location=location,
            moment=moment,
            alignment=alignment,
            limiting_magnitude=limiting_magnitude,
        )
        conditions = self.planner.sky_conditions(location, moment, limiting_magnitude)
        self._send_json(
            {
                "observer": {
                    "latitude_deg": location.latitude_deg,
                    "longitude_deg": location.longitude_deg,
                    "elevation_m": location.elevation_m,
                },
                "alignment": {
                    "yaw_offset_deg": alignment.yaw_offset_deg,
                    "pitch_offset_deg": alignment.pitch_offset_deg,
                    "roll_offset_deg": alignment.roll_offset_deg,
                },
                "visibility": {
                    "score": _float(query, "visibility_score", 8.0),
                    "limiting_magnitude": round(limiting_magnitude, 3),
                },
                "sky": conditions.to_dict(),
                "time_utc": moment.isoformat(),
                "time": _time_payload(query, moment),
                "catalog": {
                    "fixed_object_count": len(self.planner.catalog.all()),
                    "dynamic_object_count": len(self.planner.ephemeris.objects_at(moment)),
                    "sources": self.planner.catalog.metadata.get("sources", []),
                },
                "objects": [item.to_dict() for item in objects],
            }
        )

    def _send_reverse(self, query: dict[str, list[str]]) -> None:
        location, alignment, moment = _request_state(query)
        limiting_magnitude = _limiting_magnitude(query)
        camera_altitude_deg = _float(query, "camera_alt", 45.0)
        camera_azimuth_deg = _float(query, "camera_az", 0.0)
        field_of_view_deg = _float(query, "fov", 18.0)
        matches = self.planner.objects_near_direction(
            location=location,
            moment=moment,
            alignment=alignment,
            camera_altitude_deg=camera_altitude_deg,
            camera_azimuth_deg=camera_azimuth_deg,
            field_of_view_deg=field_of_view_deg,
            limiting_magnitude=limiting_magnitude,
        )
        self._send_json(
            {
                "camera": {
                    "altitude_deg": camera_altitude_deg,
                    "azimuth_deg": camera_azimuth_deg,
                    "field_of_view_deg": field_of_view_deg,
                },
                "visibility": {
                    "score": _float(query, "visibility_score", 8.0),
                    "limiting_magnitude": round(limiting_magnitude, 3),
                },
                "objects": matches,
            }
        )

    def _send_search(self, query: dict[str, list[str]]) -> None:
        search_query = _first(query, "q", "")
        _, _, moment = _request_state(query)
        static_matches = self.planner.catalog.search(search_query)
        dynamic_matches = [
            item
            for item in self.planner.ephemeris.objects_at(moment)
            if search_query.lower() in f"{item.name} {item.object_type}".lower()
        ]
        matches = dynamic_matches + static_matches
        self._send_json({"objects": [item.to_dict() for item in matches]})

    def _send_static(self, path: Path) -> None:
        resolved = path.resolve()
        static_root = STATIC_DIR.resolve()
        if static_root not in resolved.parents and resolved != static_root:
            self._send_json({"error": "Invalid static path"}, status=HTTPStatus.BAD_REQUEST)
            return

        if not resolved.exists() or not resolved.is_file():
            self._send_json({"error": "Static file not found"}, status=HTTPStatus.NOT_FOUND)
            return

        content_type = mimetypes.guess_type(str(resolved))[0] or "application/octet-stream"
        body = resolved.read_bytes()
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _send_json(self, payload: dict[str, Any], status: HTTPStatus = HTTPStatus.OK) -> None:
        body = json.dumps(payload, indent=2).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, format: str, *args: Any) -> None:
        _safe_print(f"{self.address_string()} - {format % args}")


def run_server(host: str = "127.0.0.1", port: int = 8765) -> None:
    server = ThreadingHTTPServer((host, port), NightskyRequestHandler)
    _safe_print(f"Nightsky Camera Planner running at http://{host}:{port}")
    _safe_print("Press Ctrl+C to stop.")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        _safe_print("\nStopping Nightsky Camera Planner.")
    finally:
        server.server_close()
