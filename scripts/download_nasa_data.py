"""Download NASA POWER 2019 to 2022: python scripts/download_nasa_data.py FOLDER (internet)."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["download", "nasa"]
    sys.exit(main())
