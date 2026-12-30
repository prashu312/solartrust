"""Run every demonstration check on the running application."""
import sys

from solartrust import main

if __name__ == "__main__":
    sys.argv[1:1] = ["verify"]
    sys.exit(main())
