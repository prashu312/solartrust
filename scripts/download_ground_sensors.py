"""Download the PVDAQ ground files: python scripts/download_ground_sensors.py FOLDER (internet)."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["download", "ground"]
    sys.exit(main())
