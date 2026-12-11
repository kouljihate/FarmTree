import os
import logging
from logging.handlers import RotatingFileHandler

LOG_DIR = os.path.join(os.path.dirname(__file__), "..", "data", "logs")
LOG_FILE = os.path.join(LOG_DIR, "app.log")

_logger: logging.Logger | None = None


def get_logger() -> logging.Logger:
    global _logger
    if _logger is None:
        _setup_logging()
    return _logger


def _default_level() -> int:
    """INFO in a normal run; DEBUG only when FARMTREE_DEBUG is set.

    The shipped build used to log at DEBUG unconditionally, which fills the log
    file with per-operation detail about the user's trees.
    """
    return logging.DEBUG if os.environ.get("FARMTREE_DEBUG") else logging.INFO


def _setup_logging(level: int | None = None) -> logging.Logger:
    global _logger
    os.makedirs(LOG_DIR, exist_ok=True)
    if level is None:
        level = _default_level()

    _logger = logging.getLogger("farmtree")
    _logger.setLevel(level)

    if _logger.handlers:
        return _logger

    fh = RotatingFileHandler(
        LOG_FILE, maxBytes=5 * 1024 * 1024, backupCount=3, encoding="utf-8"
    )
    fh.setLevel(level)
    fh.setFormatter(
        logging.Formatter(
            "%(asctime)s [%(levelname)s] %(message)s",
            datefmt="%Y-%m-%d %H:%M:%S",
        )
    )
    _logger.addHandler(fh)
    return _logger


def read_logs(num_lines: int = 200) -> list[str]:
    try:
        if not os.path.exists(LOG_FILE):
            return ["[No logs yet]"]
        with open(LOG_FILE, "r", encoding="utf-8") as f:
            lines = f.readlines()
        return lines[-num_lines:]
    except Exception:
        return ["[Error reading log file]"]


def clear_logs() -> None:
    try:
        if os.path.exists(LOG_FILE):
            with open(LOG_FILE, "w", encoding="utf-8") as f:
                f.truncate(0)
        for handler in (_logger.handlers if _logger else []):
            if hasattr(handler, "doRollover"):
                try:
                    handler.doRollover()
                except Exception:
                    pass
    except Exception:
        pass


def log_click(action: str, details: str = "") -> None:
    """Record a user click/interaction in the local log."""
    try:
        logger = get_logger()
        logger.info("CLICK action=%s details=%s", action, details)
    except Exception:
        pass


def export_logs() -> str:
    try:
        export_dir = os.path.join(LOG_DIR)
        os.makedirs(export_dir, exist_ok=True)
        from datetime import datetime
        ts = datetime.now().strftime("%Y%m%d_%H%M%S")
        dst = os.path.join(export_dir, f"export_{ts}.txt")
        if os.path.exists(LOG_FILE):
            with open(LOG_FILE, "r", encoding="utf-8") as f:
                data = f.read()
        else:
            data = "[No logs]"
        with open(dst, "w", encoding="utf-8") as f:
            f.write(data)
        return dst
    except Exception:
        return ""
