"""Single-row, atomic local SQLite store for unified LLM credentials and routing."""

from __future__ import annotations

import os
import sqlite3
from pathlib import Path

from .types import LLMConfigError, LLMStoreState


class LLMStore:
    """Private local SQLite store (0700 dir / 0600 file on POSIX) with CAS updates."""

    def __init__(self, directory: Path) -> None:
        self.path = directory / "state.sqlite3"

    def _connect(self) -> sqlite3.Connection:
        try:
            self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
            if self.path.is_symlink() or self.path.parent.is_symlink():
                raise LLMConfigError("unsafe_credential_path")
            try:
                os.chmod(self.path.parent, 0o700)
            except OSError:
                pass
            fd = os.open(self.path, os.O_CREAT | os.O_WRONLY, 0o600)
            os.close(fd)
            try:
                os.chmod(self.path, 0o600)
            except OSError:
                pass
            connection = sqlite3.connect(self.path, timeout=2)
            connection.execute(
                "CREATE TABLE IF NOT EXISTS state "
                "(id INTEGER PRIMARY KEY CHECK(id=1), revision INTEGER, payload TEXT)"
            )
            connection.execute(
                "INSERT OR IGNORE INTO state VALUES (1, 0, ?)",
                (LLMStoreState().private_json(),),
            )
            connection.commit()
            return connection
        except LLMConfigError:
            raise
        except (OSError, sqlite3.Error):
            raise LLMConfigError("credential_storage_unavailable") from None

    def read(self) -> LLMStoreState:
        connection = self._connect()
        try:
            row = connection.execute(
                "SELECT revision, payload FROM state WHERE id=1"
            ).fetchone()
            if row is None:
                raise LLMConfigError("credential_storage_invalid")
            state = LLMStoreState.model_validate_json(row[1])
            state.revision = int(row[0])
            return state
        except LLMConfigError:
            raise
        except (ValueError, sqlite3.Error, TypeError):
            raise LLMConfigError("credential_storage_invalid") from None
        finally:
            connection.close()

    def save(self, state: LLMStoreState) -> None:
        connection = self._connect()
        try:
            updated = connection.execute(
                "UPDATE state SET revision=revision+1, payload=? WHERE id=1 AND revision=?",
                (state.private_json(), state.revision),
            )
            if updated.rowcount != 1:
                raise LLMConfigError("routing_changed_reload", 409)
            connection.commit()
            state.revision += 1
        except LLMConfigError:
            raise
        except sqlite3.Error:
            raise LLMConfigError("credential_storage_unavailable") from None
        finally:
            connection.close()
