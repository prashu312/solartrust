"""Prepare everything the offline demonstration needs. Safe to repeat."""
import sys

from solartrust import main

if __name__ == "__main__":
    sys.argv[1:1] = ["prepare"]
    sys.exit(main())
