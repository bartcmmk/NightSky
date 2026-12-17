# Data Audit: is the sky data real, and how accurate is it?

First audit: 2026-12-10. All problems it found were fixed the same day (version 0.3.0).

Method: read all code, regenerated the catalog from the raw source files, and compared
computed Sun/Moon/planet positions and brightness against NASA JPL Horizons (observer
at Amsterdam, 3 dates between June 2026 and July 2027, plus 24 hours of samples near
the horizon for refraction). The core formulas are also unit-tested against the worked
examples in Meeus, "Astronomical Algorithms" (`tests/test_accuracy.py`).

## Verdict

**No mock data.** Every star, galaxy, nebula and cluster comes from real catalogs; the
Sun, Moon and planets are computed from real orbital models.

## Sources

| Item | Source |
|---|---|
| 8,920 stars (mag <= 6.5) with proper motion | HYG Database v4.2 (Hipparcos/Yale/Gliese) |
| 613 deep-sky objects | OpenNGC `NGC.csv` + `addendum.csv` |
| Planets and Sun | NASA/JPL approximate Keplerian elements (valid 1800-2050) |
| Moon | Meeus ch. 47 (ELP-2000/82, 120 periodic terms) |
| Planet brightness | Mallama & Hilton (2018), the formulas JPL Horizons uses |
| Constellation figures (88) | Stellarium "modern" sky culture, lines between Hipparcos stars; all 711 line stars matched in HYG |

## Accuracy now, compared with NASA JPL Horizons

| Object | Pointing error (alt/az) | Brightness error | Before the fixes |
|---|---|---|---|
| Sun | 0.001 – 0.006 deg | 0.01 mag | not in the app |
| Moon | 0.0004 – 0.002 deg | 0.03 – 0.05 mag | 0.7 – 2.3 deg, magnitude always -12.7 |
| Mercury, Venus, Mars | 0.000 – 0.007 deg | 0.00 – 0.07 mag | ~0.37 deg, fixed magnitudes (Mars off by 2.3 mag) |
| Jupiter | 0.009 – 0.03 deg | 0.00 mag | ~0.35 deg |
| Saturn | ~0.07 deg | 0.04 mag | ~0.30 deg |
| Uranus, Neptune | 0.001 – 0.009 deg | 0.02 – 0.07 mag | ~0.38 deg |
| Stars / deep sky | same pipeline as the planets (precession, nutation, aberration, proper motion); Meeus test passes to 0.0001 deg | catalog values | ~0.37 deg |
| Refraction, objects above the horizon | <= 0.003 deg vs JPL | | not applied (up to 0.57 deg) |

The remaining 0.03–0.07 deg for Jupiter and Saturn is the documented limit of JPL's
simplified orbit table. Real refraction varies with the weather by ~0.1 deg right at the
horizon.

## Fixes made

| # | Problem | Fix |
|---|---|---|
| 1 | No precession/nutation: everything ~0.37 deg off in 2026 | J2000 -> true equator of date (IAU 1976 precession + nutation), apparent sidereal time, annual aberration, star proper motion, planet light-time |
| 2 | Moon position 0.7–2.3 deg off; no parallax | Full Meeus ch. 47 series + topocentric parallax (uses the observer's elevation, taken from GPS when available) |
| 3 | Moon brightness fixed at full moon | Phase angle, illuminated %, waxing/waning, magnitude from phase and distance |
| 4 | Planet brightness fixed | Mallama & Hilton (2018) phase-angle formulas, including Saturn's ring tilt |
| 5 | No atmospheric refraction | Saemundsson formula (10 °C, 1010 hPa). Altitudes are now what you actually see; `true_altitude_deg` keeps the geometric value |
| 6 | Pleiades (M45), M40, M73 missing | OpenNGC `addendum.csv` added; Messier double star/asterism kept. M102 stays out: OpenNGC lists it as a duplicate of M101 |
| 7 | No Sun, stars "detectable" at noon | Sun added; twilight state (day / civil / nautical / astronomical / night) caps the limiting magnitude. Slewing to the Sun is blocked for safety |

## Things that are approximations by design (not bugs)

- The visibility score -> limiting magnitude mapping, the per-type penalties in
  `visibility.py` (galaxies +0.8 mag, etc.) and the twilight limiting-magnitude curve
  are hand-tuned heuristics. They are labelled as such in the code.
- Refraction assumes standard weather (10 °C, 1010 hPa).
- ΔT (TT - UTC) is fixed at 69.2 s. That's accurate to within ~1 s through about 2030
  (Moon error under 1 arcsec).
- Sky map orientation: the map is drawn like a ground map seen from above, with East on
  the right. A sky chart held overhead normally has East on the left. This was left as it is.
