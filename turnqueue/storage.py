"""Load and save bot state as a single JSON file, written atomically."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path

from .logic import State

log = logging.getLogger(__name__)


class JsonStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> State:
        if not self.path.exists():
            return State()
        try:
            return State.from_dict(json.loads(self.path.read_text(encoding="utf-8")))
        except (json.JSONDecodeError, TypeError, KeyError, ValueError):
            backup = self.path.with_suffix(".corrupt.json")
            self.path.replace(backup)
            log.warning("State file was unreadable; moved it to %s and started fresh", backup)
            return State()

    def save(self, state: State) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # Write to a temp file first so a crash never leaves a half-written file.
        fd, tmp = tempfile.mkstemp(dir=self.path.parent, suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as f:
                json.dump(state.to_dict(), f, indent=2)
            os.replace(tmp, self.path)
        except BaseException:
            Path(tmp).unlink(missing_ok=True)
            raise
