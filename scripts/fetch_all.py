#!/usr/bin/env python
"""One command for REAL data (needs internet, ~15-30 min the first time; no account or API key):

    python scripts/fetch_all.py              # check -> satellite -> verify -> population -> OSM -> database
    python scripts/fetch_all.py --skip-osm   # if Overpass/OpenStreetMap is blocked on your network

Stops at the first hard failure. Population and OSM are optional extras: if they fail the run continues and says so.
Afterwards restart the API: it uses data/processed/ automatically and ignores the synthetic demo set."""
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
PY = sys.executable


def run(script, *args, required=True):
    print(f"\n=== {script} {' '.join(args)}", flush=True)
    rc = subprocess.call([PY, str(HERE / script), *args])
    if rc != 0:
        if required:
            sys.exit(f"\n{script} failed (exit {rc}). Fix that first; nothing after it was run.")
        print(f"\nWARNING: {script} failed (exit {rc}); continuing without it.", flush=True)
    return rc == 0


def main():
    skip_osm = "--skip-osm" in sys.argv
    skip_pop = "--skip-population" in sys.argv
    run("fetch_satellite.py", "--check")
    run("fetch_satellite.py")
    run("verify_data.py")
    if not skip_pop:
        run("fetch_population.py", required=False)
    if not skip_osm:
        run("fetch_osm.py", required=False)
    run("build_database.py", required=False)
    print("\nDone. Restart:  uvicorn civitas.api:app --port 8000   (the demo banner should be gone)")


if __name__ == "__main__":
    main()
