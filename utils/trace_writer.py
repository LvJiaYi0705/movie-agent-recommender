import json
import os
import threading
import time
import uuid
from typing import Any, Dict, Optional


_lock = threading.Lock()


def _now_iso() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime())


def new_trace_id() -> str:
    return uuid.uuid4().hex


def append_jsonl(event: Dict[str, Any], trace_dir: Optional[str] = None) -> None:
    """
    Append a single event as JSONL to runs/trace.jsonl by default.

    This is intentionally lightweight (no external deps) so it works in demos.
    """
    base = trace_dir or os.getenv("TRACE_DIR", "runs")
    path = os.path.join(base, "trace.jsonl")
    os.makedirs(base, exist_ok=True)

    safe = dict(event)
    safe.setdefault("ts", _now_iso())

    line = json.dumps(safe, ensure_ascii=False)
    with _lock:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")

