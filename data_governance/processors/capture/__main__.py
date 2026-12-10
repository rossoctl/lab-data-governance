"""Run the independent Cortex capture processor."""

from __future__ import annotations

import logging
import os
import signal
from threading import Event

from data_governance import db
from data_governance.capture_source.interpretation import configured_limits
from data_governance.db.schema_version import check_schema_version

from . import driver


def main() -> int:
    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    log = logging.getLogger(__name__)
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        log.error("DATABASE_URL is required")
        return 2
    try:
        limits = configured_limits()
    except ValueError:
        log.error("Capture parser limits must be positive integers")
        return 2

    stop = Event()

    def shutdown(_signum: int, _frame: object) -> None:
        stop.set()

    signal.signal(signal.SIGTERM, shutdown)
    signal.signal(signal.SIGINT, shutdown)
    db.configure(dsn)
    try:
        check_schema_version()
        driver.run(dsn, stop, limits)
    except db.LockWaitStopped:
        pass
    finally:
        db.close_pool()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
