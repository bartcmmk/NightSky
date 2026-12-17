from __future__ import annotations

import json
from pathlib import Path

from .models import SkyObject


class SkyCatalog:
    def __init__(self, objects: list[SkyObject], metadata: dict | None = None) -> None:
        self._objects = objects
        self._by_id = {item.object_id: item for item in objects}
        self.metadata = metadata or {}

    @classmethod
    def from_json(cls, path: Path) -> "SkyCatalog":
        with path.open("r", encoding="utf-8") as file:
            payload = json.load(file)
        if isinstance(payload, dict):
            raw_objects = payload.get("objects", [])
            metadata = payload.get("metadata", {})
        else:
            raw_objects = payload
            metadata = {}
        return cls([SkyObject.from_dict(item) for item in raw_objects], metadata=metadata)

    @classmethod
    def bundled_real(cls) -> "SkyCatalog":
        return cls.from_json(Path(__file__).parent / "data" / "real_catalog.json")

    def all(self) -> list[SkyObject]:
        return list(self._objects)

    def get(self, object_id: str) -> SkyObject | None:
        return self._by_id.get(object_id)

    def search(self, query: str, limit: int = 12) -> list[SkyObject]:
        needle = query.strip().lower()
        if not needle:
            return sorted(self._objects, key=lambda item: item.magnitude)[:limit]

        scored: list[tuple[int, float, SkyObject]] = []
        for item in self._objects:
            haystack = f"{item.name} {item.object_type} {item.description}".lower()
            if needle in haystack:
                starts_with = item.name.lower().startswith(needle)
                score = 0 if starts_with else haystack.index(needle) + 1
                scored.append((score, item.magnitude, item))

        return [item for _, _, item in sorted(scored, key=lambda row: (row[0], row[1]))[:limit]]
