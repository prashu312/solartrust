"""Rebuild every hourly value from the original files and compare with the package."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["merge"]
    sys.exit(main())
