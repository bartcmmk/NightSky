from __future__ import annotations

import csv
import gzip
import json
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCES = ROOT / "nightsky_tool" / "data" / "sources"
OUTPUT = ROOT / "nightsky_tool" / "data" / "real_catalog.json"

HYG_URL = "https://astronexus.com/projects/hyg"
OPENNGC_URL = "https://github.com/mattiaverga/OpenNGC"

TYPE_MAP = {
    "G": "galaxy",
    "GGroup": "galaxy",
    "GPair": "galaxy",
    "GTrpl": "galaxy",
    "OCl": "cluster",
    "GCl": "cluster",
    "*Ass": "cluster",
    "Cl+N": "nebula",
    "HII": "nebula",
    "Neb": "nebula",
    "EmN": "nebula",
    "RfN": "nebula",
    "SNR": "nebula",
    "PN": "nebula",
}

# Messier objects whose OpenNGC type is not a deep-sky class are still wanted.
MESSIER_EXTRA_TYPE_MAP = {
    "**": "star",  # M40, a double star
    "*": "star",
    "Other": "cluster",  # M73, an asterism
}


def main() -> None:
    objects = []
    objects.extend(load_hyg_stars())
    objects.extend(load_openngc_objects())
    objects = sorted(objects, key=lambda item: (item["type"], item["magnitude"], item["name"]))

    payload = {
        "metadata": {
            "generated_by": "tools/build_real_catalog.py",
            "description": "Real-source fixed sky catalog for the Nightsky Camera Planner prototype.",
            "sources": [
                {
                    "name": "HYG Database v4.2",
                    "url": HYG_URL,
                    "license": "CC BY-SA 4.0",
                    "used_for": "Stars with apparent magnitude <= 6.5.",
                },
                {
                    "name": "OpenNGC",
                    "url": OPENNGC_URL,
                    "license": "CC BY-SA 4.0",
                    "used_for": (
                        "Messier objects and brighter named NGC/IC objects "
                        "(NGC.csv plus addendum.csv, which holds e.g. the Pleiades)."
                    ),
                },
            ],
        },
        "objects": objects,
    }
    OUTPUT.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    print(f"Wrote {len(objects)} fixed objects to {OUTPUT}")


def load_hyg_stars() -> list[dict]:
    path = SOURCES / "hygdata_v42.csv.gz"
    objects = []
    with gzip.open(path, "rt", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file):
            if row.get("proper") == "Sol":
                continue
            magnitude = parse_float(row.get("mag"))
            ra_hours = parse_float(row.get("ra"))
            dec_deg = parse_float(row.get("dec"))
            if magnitude is None or ra_hours is None or dec_deg is None:
                continue
            if magnitude > 6.5:
                continue

            pm_ra = parse_float(row.get("pmra")) or 0.0
            pm_dec = parse_float(row.get("pmdec")) or 0.0
            name = star_name(row)
            catalog_id = first_nonempty(
                prefixed("HIP", row.get("hip")),
                prefixed("HR", row.get("hr")),
                prefixed("HD", row.get("hd")),
                f"HYG {row['id']}",
            )
            description_parts = [
                "Star from HYG v4.2.",
                prefixed("Constellation", row.get("con")),
                prefixed("Spectral type", row.get("spect")),
                catalog_id,
            ]
            objects.append(
                {
                    "id": f"hyg-{row['id']}",
                    "name": name,
                    "type": "star",
                    "ra_deg": round(ra_hours * 15.0, 7),
                    "dec_deg": round(dec_deg, 7),
                    "magnitude": magnitude,
                    "description": " ".join(part for part in description_parts if part),
                    "source": "HYG Database v4.2",
                    "source_url": HYG_URL,
                    "catalog_id": catalog_id,
                    # Hipparcos proper motion, mas/yr (RA component includes cos(dec)).
                    "pm_ra_mas_yr": round(pm_ra, 2),
                    "pm_dec_mas_yr": round(pm_dec, 2),
                }
            )
    return objects


def load_openngc_objects() -> list[dict]:
    objects = []
    for filename in ["openngc_NGC.csv", "openngc_addendum.csv"]:
        path = SOURCES / filename
        if not path.exists():
            print(f"Warning: {path} is missing; skipping it.")
            continue
        objects.extend(load_openngc_file(path))
    return objects


def load_openngc_file(path: Path) -> list[dict]:
    objects = []
    with path.open("r", encoding="utf-8", newline="") as file:
        for row in csv.DictReader(file, delimiter=";"):
            object_type = row.get("Type", "")
            mapped_type = TYPE_MAP.get(object_type)
            if mapped_type is None and row.get("M", "").strip():
                mapped_type = MESSIER_EXTRA_TYPE_MAP.get(object_type)
            if mapped_type is None:
                continue

            magnitude = first_float(row.get("V-Mag"), row.get("B-Mag"))
            if magnitude is None:
                continue

            messier = row.get("M", "").lstrip("0")
            has_messier = bool(messier)
            has_common_name = bool(row.get("Common names", "").strip())
            if not has_messier and not has_common_name and magnitude > 10.0:
                continue

            ra_deg = parse_hms(row.get("RA", ""))
            dec_deg = parse_dms(row.get("Dec", ""))
            if ra_deg is None or dec_deg is None:
                continue

            preferred_name = dso_name(row, messier)
            catalog_name = first_nonempty(row.get("Name"), prefixed("M", messier))
            description = (
                f"{catalog_name}, {mapped_type} from OpenNGC. "
                f"Constellation {row.get('Const', '').strip()}."
            )
            objects.append(
                {
                    "id": f"openngc-{catalog_name.lower()}",
                    "name": preferred_name,
                    "type": mapped_type,
                    "ra_deg": round(ra_deg, 7),
                    "dec_deg": round(dec_deg, 7),
                    "magnitude": magnitude,
                    "description": description,
                    "source": "OpenNGC",
                    "source_url": OPENNGC_URL,
                    "catalog_id": catalog_name,
                }
            )
    return objects


def star_name(row: dict[str, str]) -> str:
    proper = row.get("proper", "").strip()
    if proper:
        return proper
    bayer = row.get("bayer", "").strip()
    constellation = row.get("con", "").strip()
    if bayer and constellation:
        return f"{bayer} {constellation}"
    flamsteed = row.get("flam", "").strip()
    if flamsteed and constellation:
        return f"{flamsteed} {constellation}"
    return first_nonempty(
        prefixed("HIP", row.get("hip")),
        prefixed("HR", row.get("hr")),
        prefixed("HD", row.get("hd")),
        f"HYG {row['id']}",
    )


def dso_name(row: dict[str, str], messier: str) -> str:
    common_names = [
        item.strip()
        for item in row.get("Common names", "").split(",")
        if item.strip()
    ]
    if common_names:
        return common_names[0]
    if messier:
        return f"M{messier}"
    return row.get("Name", "").strip()


def parse_hms(value: str) -> float | None:
    parts = value.strip().split(":")
    if len(parts) != 3:
        return None
    hours, minutes, seconds = (parse_float(part) for part in parts)
    if hours is None or minutes is None or seconds is None:
        return None
    return (hours + minutes / 60.0 + seconds / 3600.0) * 15.0


def parse_dms(value: str) -> float | None:
    cleaned = value.strip()
    if not cleaned:
        return None
    sign = -1 if cleaned.startswith("-") else 1
    cleaned = cleaned.lstrip("+-")
    parts = cleaned.split(":")
    if len(parts) != 3:
        return None
    degrees, minutes, seconds = (parse_float(part) for part in parts)
    if degrees is None or minutes is None or seconds is None:
        return None
    return sign * (degrees + minutes / 60.0 + seconds / 3600.0)


def parse_float(value: str | None) -> float | None:
    if value is None or value == "":
        return None
    try:
        return float(value)
    except ValueError:
        return None


def first_float(*values: str | None) -> float | None:
    for value in values:
        parsed = parse_float(value)
        if parsed is not None:
            return parsed
    return None


def prefixed(prefix: str, value: str | None) -> str:
    if value is None or not str(value).strip():
        return ""
    return f"{prefix} {str(value).strip()}"


def first_nonempty(*values: str) -> str:
    for value in values:
        if value:
            return value
    return ""


if __name__ == "__main__":
    main()

