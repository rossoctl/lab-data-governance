"""Run the independent Cortex capture processor."""

from __future__ import annotations

import argparse
import json
import logging
import os
import signal
from threading import Event
from uuid import UUID

from data_governance import db
from data_governance.capture_source import maintenance, retention
from data_governance.capture_source.config import valid_source_id
from data_governance.capture_source.interpretation import configured_limits
from data_governance.capture_source.protocol import CaptureError
from data_governance.db.schema_version import check_schema_version

from . import driver


def _source_id(value: str) -> str:
    if not valid_source_id(value):
        raise argparse.ArgumentTypeError("expected a Source ID")
    return value


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="action")
    retract = actions.add_parser("retract", help="Withdraw the entire exchange containing a capture phase.")
    retract.add_argument("source", type=_source_id)
    retract.add_argument("capture_id", type=UUID, help="Capture phase UUID from Source diagnostics.")
    rebuild = actions.add_parser("rebuild", help="Rebuild the Source's native contributions from retained captures.")
    rebuild.add_argument("source", type=_source_id)
    cleanup = actions.add_parser("cleanup", help="Remove original bytes and the parsed view of one capture phase.")
    cleanup.add_argument("source", type=_source_id)
    cleanup.add_argument("capture_id", type=UUID, help="Capture phase UUID from Source diagnostics.")
    cleanup.add_argument(
        "--metadata", action="store_true",
        help="Release the entire exchange, including its replay metadata, when it has no retained references.",
    )
    args = parser.parse_args()

    logging.basicConfig(level=os.environ.get("LOG_LEVEL", "INFO"))
    log = logging.getLogger(__name__)
    dsn = os.environ.get("DATABASE_URL")
    if not dsn:
        log.error("DATABASE_URL is required")
        return 2
    db.configure(dsn)
    try:
        check_schema_version()
        if args.action == "retract":
            print(json.dumps(maintenance.retract(args.source, args.capture_id)))
        elif args.action == "rebuild":
            print(json.dumps(maintenance.rebuild(args.source)))
        elif args.action == "cleanup":
            print(json.dumps(retention.clean(args.source, args.capture_id, metadata=args.metadata)))
        else:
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
            driver.run(dsn, stop, limits)
    except CaptureError as exc:
        log.error("%s", exc)
        return 1
    except db.LockWaitStopped:
        pass
    finally:
        db.close_pool()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
