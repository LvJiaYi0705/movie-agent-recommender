import argparse
import glob
import json
import os
from collections import Counter, defaultdict
from typing import Any, Dict, Iterable, List


def iter_events(trace_dir: str) -> Iterable[Dict[str, Any]]:
    pattern = os.path.join(trace_dir, "*.jsonl")
    for path in sorted(glob.glob(pattern)):
        with open(path, "r", encoding="utf-8") as f:
            for line in f:
                line = line.strip()
                if not line:
                    continue
                try:
                    yield json.loads(line)
                except Exception:
                    continue


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--trace-dir", default=os.getenv("TRACE_DIR", "runs"))
    args = parser.parse_args()

    by_type = Counter()
    by_intent = Counter()
    err_by_cat = Counter()
    latency_by_intent: Dict[str, List[int]] = defaultdict(list)

    for ev in iter_events(args.trace_dir):
        et = str(ev.get("type") or "")
        by_type[et] += 1

        if et == "agent_response":
            intent = str(ev.get("intent") or "")
            by_intent[intent] += 1
            lat = ev.get("latency_ms")
            if isinstance(lat, int) and lat >= 0 and intent:
                latency_by_intent[intent].append(lat)

        if et == "agent_error":
            err_by_cat[str(ev.get("category") or "")] += 1

    print(f"[trace] dir={args.trace_dir}")
    print(f"[trace] events_by_type={dict(by_type)}")
    print(f"[trace] agent_intent_counts={dict(by_intent)}")
    print(f"[trace] agent_error_by_category={dict(err_by_cat)}")

    for intent, arr in latency_by_intent.items():
        arr_sorted = sorted(arr)
        p50 = arr_sorted[len(arr_sorted) // 2] if arr_sorted else 0
        p95 = arr_sorted[int(len(arr_sorted) * 0.95) - 1] if len(arr_sorted) >= 2 else (arr_sorted[0] if arr_sorted else 0)
        print(f"[trace] latency_ms intent={intent} p50={p50} p95={p95} n={len(arr_sorted)}")


if __name__ == "__main__":
    main()

