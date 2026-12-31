import json
import os
import threading
from pathlib import Path


class JsonStore:
    """Thread-safe JSON persistence with atomic replace."""

    _SHAPE = {"members": dict, "proposals": dict, "treasury": dict,
              "parameters": dict, "counter": int}

    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.lock = threading.RLock()
        self.data = {"members": {}, "proposals": {},
                     "treasury": {"balance": 0.0, "ledger": []},
                     "parameters": {}, "counter": 0}
        if self.path and self.path.exists():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                raise ValueError(
                    f"cannot load DAO data from {self.path}: {exc}") from exc
            if not isinstance(loaded, dict):
                raise ValueError(
                    f"DAO data in {self.path} must be a JSON object")
            for key, kind in self._SHAPE.items():
                value = loaded.get(key, self.data[key])
                if isinstance(value, bool) or not isinstance(value, kind):
                    raise ValueError(
                        f"DAO data field {key!r} in {self.path} "
                        "has the wrong type")
                self.data[key] = value
            treasury = self.data["treasury"]
            if not isinstance(treasury.get("ledger", []), list):
                raise ValueError("DAO treasury ledger has the wrong type")
            treasury.setdefault("balance", 0.0)
            treasury.setdefault("ledger", [])

    def save(self):
        if not self.path:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_name(
            f"{self.path.name}.{os.getpid()}.{threading.get_ident()}.tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(self.data, indent=2, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        tmp.replace(self.path)
