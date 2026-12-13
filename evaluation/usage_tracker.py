"""Persistent, append-safe usage accounting ledger."""

from __future__ import annotations

import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Iterable


class LedgerRecoveryRequired(RuntimeError):
    pass


class UsageTracker:
    def __init__(self, ledger_path: Path):
        self.ledger_path = ledger_path
        self._lock = threading.Lock()
        self.ledger_path.parent.mkdir(parents=True, exist_ok=True)
        if not self.ledger_path.exists():
            self.ledger_path.write_text("[]\n", encoding="utf-8")

    def load(self) -> list[dict]:
        with self._lock:
            try:
                raw = self.ledger_path.read_text(encoding="utf-8")
                data = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise LedgerRecoveryRequired(
                    f"Usage ledger is corrupted: {self.ledger_path}. "
                    "Do not resume until it is repaired or explicitly recovered."
                ) from exc
            if not isinstance(data, list):
                raise LedgerRecoveryRequired(
                    f"Usage ledger root is not a list: {self.ledger_path}. Explicit recovery is required."
                )
            return data

    def append(self, record: dict) -> None:
        record = dict(record)
        record.setdefault("timestamp_utc", datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"))
        with self._lock:
            try:
                raw = self.ledger_path.read_text(encoding="utf-8")
                records = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise LedgerRecoveryRequired(
                    f"Usage ledger is corrupted: {self.ledger_path}. "
                    "Do not resume until it is repaired or explicitly recovered."
                ) from exc
            if not isinstance(records, list):
                raise LedgerRecoveryRequired(
                    f"Usage ledger root is not a list: {self.ledger_path}. Explicit recovery is required."
                )
            records.append(record)
            temp = self.ledger_path.with_suffix(".tmp")
            temp.write_text(json.dumps(records, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
            temp.replace(self.ledger_path)

    def append_many(self, records: Iterable[dict]) -> None:
        for record in records:
            self.append(record)
