# Nightsky Camera Planner

A modular prototype for planning night-sky photography targets and, later, driving a
two-axis camera mount.

This version uses real fixed-object catalogs plus computed solar-system positions
and a browser-based interactive sky map. It is intentionally dependency-light so it
can run directly from VSCode while the hardware layer is still being designed.

## Run

Double-click `Start Nightsky.bat` (Windows), or open PowerShell in this folder and
start the local server:

```powershell
python -m nightsky_tool
```

Requires Python 3.10 or newer; no extra packages are needed.

Leave that PowerShell window open while using the app. Then open this address in a
browser:

```text
http://127.0.0.1:8765
```

To stop the app, click the PowerShell window and press `Ctrl+C`.

If PowerShell says `python` is not recognized, try the Python launcher:

```powershell
py -m nightsky_tool
```

If you want another port:

```powershell
python -m nightsky_tool --port 9000
```

Then open:

```text
http://127.0.0.1:9000
```

## What works now

- Observer location:
  - Uses the device GPS / browser location automatically (the browser or phone asks
    for permission first). Press "Use my location (GPS)" to retry.
  - Or type one of these in the single Location field and press Set:
    - coordinates pasted from Google Maps: `51.86696587135785, 5.844215825916759`
      (the town and country of those coordinates are shown underneath, so a typo or
      swapped latitude/longitude is obvious; needs internet)
    - degrees with hemispheres: `51.86696° N, 5.84421° E` or `51°52'01.1"N 5°50'39.2"E`
    - a city or address: `Nijmegen`, `Hoofdstraat 1, Nijmegen` (looked up with
      OpenStreetMap Nominatim; needs internet)
  - The last location is remembered on that device. Before any location is set the
    app falls back to Amsterdam and says so.
  - GPS only works when the page is opened as `http://127.0.0.1` / `localhost` or
    over https (a browser security rule). Opening the laptop server from a phone via
    `http://192.168.x.x:8765` blocks GPS; type the location there instead, or use
    the Android APK.
- Enter local observation time, or use the current local browser time.
- Adjust simulated platform offsets for yaw, pitch, and roll.
- Rotate the projected sky map by changing the camera/view heading.
- Click empty sky to point the simulated camera view there.
- Reverse search the current camera field of view.
- Filter the map with a light-pollution visibility score.
- Calibrate visibility with bright/faint reference targets.
- Search/select stars, galaxies, nebulae, constellations, the Moon, and planets.
- Constellations toggle (top bar): draws the 88 IAU constellation figures with names.
  Light-blue dotted lines connect stars you can see right now; grey dashed lines mean
  at least one of the two stars is too faint for the current visibility score, below
  the horizon, or washed out by twilight. Stars of a figure are drawn (dimmed) even
  with "Detectable only" on. Searching a constellation (Latin or English name, e.g.
  "Orion" or "Southern Cross") selects it, draws it even when the toggle is off, and
  "Point camera at constellation" turns the simulated camera view to its centre.
- Send a selected target to a simulated mount controller.

The simulated mount controller does not talk to hardware. It returns the azimuth
and altitude angles that a future motor driver would receive.

The browser sends its local timezone name and date-specific UTC offset with each
request. The backend converts that local time to UTC internally before doing
sidereal-time and ephemeris calculations.

## Data Accuracy

See `DATA_AUDIT.md` for the audit of the star, deep-sky, planet and Moon data
against the source catalogs and NASA JPL Horizons.

## Data Sources

- Stars are generated from HYG Database v4.2, using stars with apparent magnitude
  `<= 6.5`.
  Star positions include proper motion.
- Deep-sky objects are generated from OpenNGC (`NGC.csv` + `addendum.csv`), including
  all Messier objects except M102 (a duplicate of M101) and brighter named NGC/IC objects.
- Constellation lines come from Stellarium's "modern" sky culture (IAU
  constellations, CC BY-SA 4.0), stored in
  `nightsky_tool/data/sources/stellarium_modern_index.json`.
- Sun and planet positions are computed at runtime from NASA/JPL Keplerian elements
  (1800-2050) with light-time correction; planet brightness uses Mallama & Hilton (2018).
- The Moon uses the full Meeus ch. 47 series with topocentric parallax, phase and
  phase-dependent brightness.
- All positions go through precession, nutation, aberration and atmospheric
  refraction. Compared with NASA JPL Horizons, the Sun, Moon and most planets are
  within 0.01 deg and Jupiter/Saturn within 0.07 deg (see `DATA_AUDIT.md`).
- The Sun's altitude sets a day/twilight/night state, which limits which objects
  count as detectable. Slewing the mount to the Sun is blocked.

Raw downloaded sources live in:

```text
nightsky_tool/data/sources/
```

The app loads the compact generated catalog:

```text
nightsky_tool/data/real_catalog.json
```

To regenerate that catalog after refreshing the raw source files:

```powershell
python tools\build_real_catalog.py
```

## Project Structure

```text
nightsky_tool/
  __main__.py          CLI entry point
  astronomy.py         Time, sidereal time, RA/Dec to Alt/Az math
  catalog.py           Catalog loading and searching
  planner.py           Combines catalog, observer inputs, and mount commands
  mount.py             Dummy mount controller and future hardware interface
  models.py            Shared dataclasses
  server.py            Small local HTTP API and static file server
  data/
    real_catalog.json  Generated fixed-object catalog
    constellations.json Generated constellation line figures
    sources/           Downloaded HYG/OpenNGC source files
  solar_system.py      Runtime Moon and planet position provider
  static/
    index.html         Browser UI
    styles.css         App styling
    app.js             Interactive sky map
tests/
  test_astronomy.py
  test_planner.py
  test_solar_system.py
  test_accuracy.py     Checks against Meeus worked examples
```

## Suggested Next Steps

1. Optionally replace the JPL approximate planet elements with Skyfield/JPL DE
   ephemerides to get Jupiter/Saturn below 0.01 deg.
2. Add a calibration workflow for leveling the platform and finding true north.
3. Replace `DummyMountController` with a serial, USB, or GPIO motor controller.
4. Package the app with PyInstaller, Briefcase, or a small local installer once
   the hardware flow stabilizes.

For the real data layer, keep fixed-object catalogs and moving-object ephemerides
separate. Stars and galaxies can be stored by right ascension and declination;
planets and the Moon need time-dependent positions.
