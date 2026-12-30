"""Test whether readings mark the start or the end of an interval."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["timestamps"]
    sys.exit(main())
