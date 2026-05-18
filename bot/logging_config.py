"""
bot.logging_config
------------------
Centralised logging setup for the trading bot.

Architecture
~~~~~~~~~~~~
* One **root logger** named ``"trading_bot"`` is created and configured once
  by ``setup_logging()``.
* All other modules obtain a child logger via ``get_logger(__name__)``, which
  produces hierarchical names like ``trading_bot.bot.client``.  Records
  propagate up to the root logger automatically, so handlers only need to be
  registered once.

Handlers
~~~~~~~~
``RotatingFileHandler``
    Writes every record at ``DEBUG`` and above to ``trading_bot.log`` in the
    project root.  Rotates when the file reaches 5 MB; keeps 3 backups.
    Format: ``YYYY-MM-DD HH:MM:SS | LEVEL    | module | message``

``StreamHandler`` (console)
    Writes records at ``INFO`` and above to ``stderr``.
    Format: ``LEVEL    | message``  (no timestamp — keeps the terminal clean)

Call ``setup_logging()`` **once** at application startup (i.e. in
``cli.py``'s ``@app.callback()``).  Subsequent calls are safe — a guard
prevents duplicate handlers from being added.
"""

from __future__ import annotations

import logging
import logging.handlers
from pathlib import Path

# ---------------------------------------------------------------------------
# Constants — all tuneable from one place
# ---------------------------------------------------------------------------

#: Logger name that sits at the root of the bot's logging hierarchy.
ROOT_LOGGER_NAME: str = "trading_bot"

#: Log file path (project root, next to cli.py).
LOG_FILE_PATH: Path = Path("trading_bot.log")

#: Maximum size of a single log file before rotation (5 MB).
MAX_BYTES: int = 5 * 1024 * 1024

#: Number of rotated backup files to keep alongside the active log.
BACKUP_COUNT: int = 3

#: File handler captures everything — DEBUG and above.
FILE_LOG_LEVEL: int = logging.DEBUG

#: Console handler shows only INFO and above to avoid noisy debug output.
CONSOLE_LOG_LEVEL: int = logging.INFO

#: Root logger level must be at least as permissive as the most verbose
#: handler so that DEBUG records are not filtered before reaching the file.
ROOT_LOG_LEVEL: int = logging.DEBUG

# ---------------------------------------------------------------------------
# Format strings
# ---------------------------------------------------------------------------

#: File format — full audit trail.
#: Example: ``2024-01-15 09:23:41 | DEBUG    | bot.client | Placing order …``
_FILE_FORMAT: str = "%(asctime)s | %(levelname)-8s | %(name)s | %(message)s"

#: Date format used in the file handler.
_DATE_FORMAT: str = "%Y-%m-%d %H:%M:%S"

#: Console format — concise, no timestamp.
#: Example: ``INFO     | BinanceClient initialised.``
_CONSOLE_FORMAT: str = "%(levelname)-8s | %(message)s"

# ---------------------------------------------------------------------------
# Internal state — guards against duplicate handler registration
# ---------------------------------------------------------------------------

_logging_configured: bool = False


# ---------------------------------------------------------------------------
# Public API
# ---------------------------------------------------------------------------


def setup_logging() -> logging.Logger:
    """
    Initialise the ``"trading_bot"`` root logger with file and console handlers.

    Safe to call multiple times — the second and subsequent calls are no-ops
    and return the already-configured logger.  This means it is fine to call
    ``setup_logging()`` at the top of a test module without worrying about
    handler duplication.

    The file handler target is ``trading_bot.log`` in the **current working
    directory** at the time of the first call (normally the project root when
    the CLI is invoked from there).

    Returns
    -------
    logging.Logger
        The configured ``"trading_bot"`` logger, ready for use.
    """
    global _logging_configured

    root_logger = logging.getLogger(ROOT_LOGGER_NAME)

    if _logging_configured:
        # Already set up — return the existing logger without touching it.
        return root_logger

    # Set the root logger's own level to DEBUG so that handlers can each
    # apply their own (potentially stricter) level filter independently.
    root_logger.setLevel(ROOT_LOG_LEVEL)

    # Build and attach the two handlers.
    root_logger.addHandler(_build_file_handler())
    root_logger.addHandler(_build_console_handler())

    # Prevent records from bubbling up to the Python root logger (avoids
    # duplicate output if the caller has their own root-level handlers).
    root_logger.propagate = False

    _logging_configured = True

    root_logger.debug(
        "Logging initialised — file=%s (DEBUG+), console (INFO+).",
        LOG_FILE_PATH.resolve(),
    )

    return root_logger


def get_logger(name: str) -> logging.Logger:
    """
    Return a child logger scoped to a specific module.

    Ensures ``setup_logging()`` has been called at least once with sensible
    defaults before returning the logger, so that callers at module import
    time (before ``cli.py`` runs its ``@app.callback``) still get a
    functioning logger rather than a silent no-op.

    Usage in any module::

        from bot.logging_config import get_logger
        logger = get_logger(__name__)

    Parameters
    ----------
    name : str
        Typically ``__name__`` of the calling module.  For a file at
        ``bot/client.py`` this would be ``"bot.client"``, producing a
        child logger named ``"trading_bot.bot.client"`` in the hierarchy.

    Returns
    -------
    logging.Logger
        A logger whose records propagate automatically to the
        ``"trading_bot"`` root logger and therefore to both the file and
        console handlers.
    """
    # Guarantee the root logger is configured even if setup_logging() was
    # never called explicitly (e.g. during unit tests or interactive use).
    if not _logging_configured:
        setup_logging()

    # Build the full hierarchical name so the record shows the exact module.
    full_name = f"{ROOT_LOGGER_NAME}.{name}"
    return logging.getLogger(full_name)


# ---------------------------------------------------------------------------
# Private builder helpers
# ---------------------------------------------------------------------------


def _build_file_handler() -> logging.handlers.RotatingFileHandler:
    """
    Construct the rotating file handler that captures DEBUG-and-above records.

    Creates ``trading_bot.log`` in the current working directory.  When the
    file grows past ``MAX_BYTES`` (5 MB) it is rotated; up to ``BACKUP_COUNT``
    (3) historical files are retained as ``trading_bot.log.1``,
    ``trading_bot.log.2``, etc.

    Returns
    -------
    logging.handlers.RotatingFileHandler
        A fully configured handler ready to be attached to a logger.
    """
    handler = logging.handlers.RotatingFileHandler(
        filename=LOG_FILE_PATH,
        maxBytes=MAX_BYTES,
        backupCount=BACKUP_COUNT,
        encoding="utf-8",
        delay=True,  # Don't create the file until the first record is emitted.
    )
    handler.setLevel(FILE_LOG_LEVEL)
    handler.setFormatter(
        logging.Formatter(fmt=_FILE_FORMAT, datefmt=_DATE_FORMAT)
    )
    return handler


def _build_console_handler() -> logging.StreamHandler:
    """
    Construct the console (stderr) handler that shows INFO-and-above records.

    Uses a minimal format (level + message only) to keep the terminal output
    clean and scannable during normal operation.  Debug messages are
    intentionally suppressed on the console; they are always available in the
    log file.

    Returns
    -------
    logging.StreamHandler
        A fully configured handler ready to be attached to a logger.
    """
    handler = logging.StreamHandler()
    handler.setLevel(CONSOLE_LOG_LEVEL)
    handler.setFormatter(logging.Formatter(fmt=_CONSOLE_FORMAT))
    return handler
