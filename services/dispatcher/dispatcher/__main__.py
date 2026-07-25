"""``python -m dispatcher`` — the container entrypoint."""

import sys

from dispatcher.main import main

if __name__ == "__main__":
    sys.exit(main())
