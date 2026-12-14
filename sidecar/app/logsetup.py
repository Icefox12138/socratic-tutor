"""File logging for the sidecar (`--log-file` / `SOCRATIC_LOG_FILE`).

uvicorn writes to stdout/stderr only. Under a shell redirect that is enough, but
a dogfood session or a deployment wants the request log on disk even when the
process was started by something that owns its console. This module adds one
rotating handler to the root logger, to the `uvicorn` logger (its `error` child
propagates there, so attaching separately would duplicate lines) and to
`uvicorn.access` (which uvicorn configures with `propagate=False`). Console
output is unchanged.

Configuration is idempotent and switchable: the same path is a no-op, a different
path replaces the previous file, and `reset()` detaches it (tests, embedding).

Rotation: `SOCRATIC_LOG_MAX_BYTES` (default 5 MiB) and `SOCRATIC_LOG_BACKUPS`
(default 3) per file, so a long-running deployment cannot fill the disk.
"""
import logging
import logging.handlers
import os

FORMAT = "%(asctime)s %(levelname)-8s %(name)s: %(message)s"
DEFAULT_MAX_BYTES = 5 * 1024 * 1024
DEFAULT_BACKUPS = 3
#: `uvicorn.error` is deliberately absent: it propagates to `uvicorn`, and a
#: second handler there would write every startup line twice.
_UVICORN_LOGGERS = ("uvicorn", "uvicorn.access")

_state = {"path": None, "handler": None, "root_level": None, "logger_levels": {}}


def _level(value, default=logging.INFO):
    if isinstance(value, int):
        return value
    return getattr(logging, str(value or "").upper(), default)


def _build_handler(path, level):
    handler = logging.handlers.RotatingFileHandler(
        path,
        maxBytes=int(os.environ.get("SOCRATIC_LOG_MAX_BYTES", DEFAULT_MAX_BYTES)),
        backupCount=int(os.environ.get("SOCRATIC_LOG_BACKUPS", DEFAULT_BACKUPS)),
        encoding="utf-8",
    )
    handler.setFormatter(logging.Formatter(FORMAT))
    handler.setLevel(level)
    return handler


def configure(log_file=None, level=None):
    """Attach the rotating file handler; return its absolute path, or None.

    `log_file` defaults to `SOCRATIC_LOG_FILE`; an empty value resets the module.
    `level` defaults to `SOCRATIC_LOG_LEVEL` (info).
    """
    raw = log_file if log_file is not None else os.environ.get("SOCRATIC_LOG_FILE", "")
    raw = str(raw or "").strip()
    if not raw:
        reset()
        return None
    path = os.path.abspath(os.path.expanduser(raw))
    if _state["path"] == path:
        return path
    reset()
    directory = os.path.dirname(path)
    if directory:
        os.makedirs(directory, exist_ok=True)
    log_level = _level(level if level is not None else os.environ.get("SOCRATIC_LOG_LEVEL"))
    handler = _build_handler(path, log_level)

    root = logging.getLogger()
    if root.level == logging.NOTSET or root.level > log_level:
        _state["root_level"] = root.level
        root.setLevel(log_level)
    root.addHandler(handler)

    levels = {}
    for name in _UVICORN_LOGGERS:
        logger = logging.getLogger(name)
        if logger.level == logging.NOTSET:
            levels[name] = logger.level
            logger.setLevel(log_level)
        logger.addHandler(handler)
    _state.update(path=path, handler=handler, logger_levels=levels)
    logging.getLogger(__name__).info(
        "file log: %s (level %s, %d B x %d backups)", path,
        logging.getLevelName(log_level), handler.maxBytes, handler.backupCount)
    return path


def reset():
    """Detach and close the handler this module installed, if any."""
    handler = _state.get("handler")
    if handler is None:
        return
    root = logging.getLogger()
    root.removeHandler(handler)
    for name in _UVICORN_LOGGERS:
        logging.getLogger(name).removeHandler(handler)
    for name, level in (_state.get("logger_levels") or {}).items():
        logging.getLogger(name).setLevel(level)
    if _state.get("root_level") is not None:
        root.setLevel(_state["root_level"])
    handler.close()
    _state.update(path=None, handler=None, root_level=None, logger_levels={})


def current_path():
    """The attached log file, or None."""
    return _state.get("path")
