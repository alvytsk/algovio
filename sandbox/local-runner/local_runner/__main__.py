"""``python -m local_runner`` — the container entrypoint."""

import asyncio

from local_runner.service import main

if __name__ == "__main__":
    asyncio.run(main())
