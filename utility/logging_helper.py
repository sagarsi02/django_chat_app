"""
Responsibility:
Centralize logging setup for the whole app with IST timestamp formatting.
"""

import logging
from datetime import datetime
from zoneinfo import ZoneInfo

IST_TZ = ZoneInfo("Asia/Kolkata")
class ISTFormatter(logging.Formatter):
    """
    Responsibility:
    Format log timestamps in IST for consistent operational visibility.
    """

    def formatTime(self, record, datefmt=None):
        dt = datetime.fromtimestamp(record.created, tz=IST_TZ)
        if datefmt:
            return dt.strftime(datefmt)
        return dt.strftime("%Y-%m-%d %H:%M:%S %Z")


def setup_application_logging():
    """
    Responsibility:
    Configure app-wide logging exactly once with IST timestamp output.
    """
    root_logger = logging.getLogger()
    if getattr(root_logger, "_app_logging_configured", False):
        return

    handler = logging.StreamHandler()
    handler.setFormatter(
        ISTFormatter("%(asctime)s | %(levelname)s | %(message)s")
    )

    root_logger.handlers = [handler]
    root_logger.setLevel(logging.INFO)
    root_logger._app_logging_configured = True
