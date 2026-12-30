"""Download original files: python scripts/download_real_data.py ground|nasa|nsrdb FOLDER (internet)."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["download"]
    sys.exit(main())
