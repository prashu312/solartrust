"""Load the verified package into the database. Safe to repeat."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["import"]
    sys.exit(main())
