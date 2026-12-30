"""Remove temporary demonstration items from the running application."""
import sys

from solartrust import main

if __name__ == "__main__":
    sys.argv[1:1] = ["reset"]
    sys.exit(main())
