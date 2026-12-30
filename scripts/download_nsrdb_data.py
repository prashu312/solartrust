"""How to read NSRDB from the public archive: python scripts/download_nsrdb_data.py FOLDER."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["download", "nsrdb"]
    sys.exit(main())
