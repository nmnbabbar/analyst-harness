import json
import logging
from datetime import UTC, datetime


class EventFormatter(logging.Formatter):
    """Only emit identifiers and event names. Keep data and paths out of logs."""

    def format(self, record: logging.LogRecord) -> str:
        fields = {
            "time": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "event": record.getMessage(),
        }
        for key in ("run_id", "artifact_id", "error_type"):
            if hasattr(record, key):
                fields[key] = str(getattr(record, key))
        return json.dumps(fields)


def configure_logging(level: str) -> None:
    logger = logging.getLogger("analyst")
    handler = logging.StreamHandler()
    handler.setFormatter(EventFormatter())
    logger.handlers = [handler]
    logger.propagate = False
    logger.setLevel(level)
