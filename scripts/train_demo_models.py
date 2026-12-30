"""Prepare the database, including the three demonstration models. Safe to repeat."""
import sys

from solartrust import main

if __name__ == "__main__":
    sys.argv[1:1] = ["prepare"]
    sys.exit(main())
