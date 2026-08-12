"""Customs Optimization Engine — POC backend."""
import asyncio
import sys

# psycopg's async mode cannot run on Windows' default ProactorEventLoop. Select
# the SelectorEventLoop policy at import time so both uvicorn and the setup
# script pick it up before any loop is created.
if sys.platform == "win32":
    asyncio.set_event_loop_policy(asyncio.WindowsSelectorEventLoopPolicy())
