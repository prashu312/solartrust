"""Prepare if needed and start the application: http://127.0.0.1:8000"""
import sys

from solartrust import main

if __name__ == "__main__":
    sys.argv[1:1] = ["start"]
    sys.exit(main())
