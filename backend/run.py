"""Backend launcher.

On Windows psycopg's async mode requires a SelectorEventLoop, but uvicorn's
default launch path creates a ProactorEventLoop. We bypass that by creating a
SelectorEventLoop ourselves and running uvicorn's server coroutine on it.

Run:  python run.py
"""
import asyncio
import os
import sys

import uvicorn


def main() -> None:
    config = uvicorn.Config(
        "app.main:app",
        host=os.environ.get("HOST", "127.0.0.1"),
        port=int(os.environ.get("PORT", "8000")),
        loop="asyncio",
        reload=False,  # the reloader would spawn a worker on the default loop
    )
    server = uvicorn.Server(config)
    if sys.platform == "win32":
        loop = asyncio.SelectorEventLoop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(server.serve())
    else:
        asyncio.run(server.serve())


if __name__ == "__main__":
    main()
