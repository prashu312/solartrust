"""Fetch one known day from NASA POWER and compare it with the archive (internet)."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["sources"]
    sys.exit(main())
