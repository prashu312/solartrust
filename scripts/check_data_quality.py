"""Record counts, gaps, duplicates and clock changes."""
import sys

from data_tools import main

if __name__ == "__main__":
    sys.argv[1:1] = ["quality"]
    sys.exit(main())
