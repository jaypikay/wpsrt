"""sxiv/nsxiv style external key handler.

The handler is an executable at ``$XDG_CONFIG_HOME/wpsrt/key-handler``.
It is called as ``key-handler <key>`` with the selected file paths on
stdin, one per line, e.g. ``key-handler w`` after ``Ctrl-x w`` in the GUI.
"""

from __future__ import annotations

import logging
import os
import subprocess
from dataclasses import dataclass
from pathlib import Path

from xdg_base_dirs import xdg_config_home

logger = logging.getLogger(__name__)

HANDLER_NAME = "key-handler"
TIMEOUT_SECONDS = 30
MAX_MESSAGE_LENGTH = 120


@dataclass(frozen=True)
class HandlerResult:
    """Outcome of one handler call; ``message`` is meant for a status line."""

    ok: bool
    message: str


def handler_path() -> Path:
    """Returns the location of the user's key handler."""
    return xdg_config_home() / "wpsrt" / HANDLER_NAME


def run_handler(
    key: str, files: list[Path], handler: Path | None = None
) -> HandlerResult:
    """Runs the key handler for ``key`` with ``files`` on stdin.

    Args:
        key: Key name, e.g. ``"w"``, ``"W"`` or ``"C-c"``.
        files: Paths passed to the handler.
        handler: Handler executable. Defaults to :func:`handler_path`.

    Returns:
        Whether the handler exited with 0, plus its first output line.
    """
    handler = handler or handler_path()
    if not handler.is_file() or not os.access(handler, os.X_OK):
        return HandlerResult(False, f"No executable key handler at {handler}")

    stdin = "".join(f"{path}\n" for path in files)
    try:
        # No shell: key and paths never reach a command line parser.
        proc = subprocess.run(
            [str(handler), key],
            input=stdin,
            capture_output=True,
            text=True,
            timeout=TIMEOUT_SECONDS,
            check=False,
        )
    except subprocess.TimeoutExpired:
        return HandlerResult(False, f"Handler timed out after {TIMEOUT_SECONDS}s")
    except OSError as error:
        return HandlerResult(False, f"Cannot run handler: {error}")

    output = (proc.stdout.strip() or proc.stderr.strip()).splitlines()
    detail = output[0][:MAX_MESSAGE_LENGTH] if output else ""
    logger.info("key-handler %s exit=%d files=%d", key, proc.returncode, len(files))
    if proc.returncode != 0:
        return HandlerResult(False, f"Handler exit {proc.returncode}: {detail}")
    return HandlerResult(True, detail or f"Handler '{key}' done")
