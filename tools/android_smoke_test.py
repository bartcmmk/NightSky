from __future__ import annotations

import json
import subprocess
import sys
import time
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen


ROOT = Path(__file__).resolve().parents[1]
PORT = 8876
HEALTH_URL = f"http://127.0.0.1:{PORT}/api/config"
OBJECTS_URL = f"http://127.0.0.1:{PORT}/api/objects?lat=52.3676&lon=4.9041&visibility_score=8"


def main() -> int:
    process = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "nightsky_tool",
            "--host",
            "127.0.0.1",
            "--port",
            str(PORT),
        ],
        cwd=ROOT,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )

    try:
        config = wait_for_json(HEALTH_URL, timeout_seconds=20)
        objects = wait_for_json(OBJECTS_URL, timeout_seconds=20)
    except Exception as error:
        print(f"Smoke test failed: {error}")
        print_process_output(process)
        return 1
    finally:
        process.terminate()
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()

    print("Nightsky backend smoke test passed.")
    print(f"Version: {config.get('version')}")
    print(f"Dummy data: {config.get('dummy_data')}")
    print(f"Objects returned: {len(objects.get('objects', []))}")
    print(f"Catalog: {objects.get('catalog', {})}")
    return 0


def wait_for_json(url: str, timeout_seconds: int) -> dict:
    deadline = time.time() + timeout_seconds
    last_error: Exception | None = None
    while time.time() < deadline:
        try:
            with urlopen(url, timeout=2) as response:
                return json.loads(response.read().decode("utf-8"))
        except (URLError, TimeoutError, json.JSONDecodeError) as error:
            last_error = error
            time.sleep(0.25)
    raise RuntimeError(f"{url} did not respond in time: {last_error}")


def print_process_output(process: subprocess.Popen[str]) -> None:
    stdout, stderr = process.communicate(timeout=5)
    if stdout:
        print("stdout:")
        print(stdout)
    if stderr:
        print("stderr:")
        print(stderr)


if __name__ == "__main__":
    raise SystemExit(main())

