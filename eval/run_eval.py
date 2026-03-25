import argparse
import json
import os
import time
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Tuple

import requests


@dataclass
class CaseResult:
    case_id: str
    ok: bool
    expected: Optional[str]
    got: Optional[str]
    latency_ms: int
    detail: str


def _read_jsonl(path: str) -> List[Dict[str, Any]]:
    rows: List[Dict[str, Any]] = []
    with open(path, "r", encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            rows.append(json.loads(line))
    return rows


def _post_json(url: str, payload: Dict[str, Any], timeout_s: float = 12.0) -> Tuple[int, Dict[str, Any], int]:
    start = time.perf_counter()
    resp = requests.post(url, json=payload, timeout=timeout_s)
    latency_ms = int((time.perf_counter() - start) * 1000)
    try:
        data = resp.json()
    except Exception:
        data = {"_raw": resp.text}
    return resp.status_code, data, latency_ms


def eval_agent_intent(base_url: str, cases_path: str) -> List[CaseResult]:
    endpoint = f"{base_url.rstrip('/')}/api/agent/chat"
    cases = _read_jsonl(cases_path)
    results: List[CaseResult] = []

    for c in cases:
        case_id = str(c.get("id") or "")
        message = str(c.get("message") or "")
        expected = c.get("expected_intent")

        if not case_id or not message:
            results.append(
                CaseResult(
                    case_id=case_id or "<missing_id>",
                    ok=False,
                    expected=str(expected) if expected is not None else None,
                    got=None,
                    latency_ms=0,
                    detail="case missing id/message",
                )
            )
            continue

        status, data, latency_ms = _post_json(endpoint, {"message": message})

        got = None
        if isinstance(data, dict):
            got = (data.get("data") or {}).get("intent")

        ok = status == 200 and (expected is None or got == expected)
        detail = ""
        if status != 200:
            detail = f"http_status={status}"
        elif expected is not None and got != expected:
            detail = f"intent_mismatch"

        results.append(
            CaseResult(
                case_id=case_id,
                ok=bool(ok),
                expected=str(expected) if expected is not None else None,
                got=str(got) if got is not None else None,
                latency_ms=latency_ms,
                detail=detail,
            )
        )

    return results


def _summarize(results: List[CaseResult]) -> Dict[str, Any]:
    total = len(results)
    passed = sum(1 for r in results if r.ok)
    latencies = [r.latency_ms for r in results if r.latency_ms > 0]
    p50 = sorted(latencies)[len(latencies) // 2] if latencies else 0
    p95 = sorted(latencies)[int(len(latencies) * 0.95) - 1] if len(latencies) >= 2 else (latencies[0] if latencies else 0)
    return {
        "total": total,
        "passed": passed,
        "pass_rate": (passed / total) if total else 0.0,
        "latency_ms_p50": p50,
        "latency_ms_p95": p95,
    }


def _write_report_md(out_path: str, base_url: str, summary: Dict[str, Any], results: List[CaseResult]) -> None:
    lines: List[str] = []
    lines.append("# Eval report\n")
    lines.append(f"- Base URL: `{base_url}`\n")
    lines.append(f"- Total: **{summary['total']}**  Passed: **{summary['passed']}**  Pass rate: **{summary['pass_rate']:.2%}**\n")
    lines.append(f"- Latency p50/p95 (ms): **{summary['latency_ms_p50']}** / **{summary['latency_ms_p95']}**\n")
    lines.append("\n## Agent intent cases\n\n")
    lines.append("| case_id | ok | expected | got | latency_ms | detail |\n")
    lines.append("| --- | --- | --- | --- | ---: | --- |\n")
    for r in results:
        lines.append(
            f"| {r.case_id} | {'✅' if r.ok else '❌'} | {r.expected or ''} | {r.got or ''} | {r.latency_ms} | {r.detail} |\n"
        )

    os.makedirs(os.path.dirname(out_path), exist_ok=True)
    with open(out_path, "w", encoding="utf-8") as f:
        f.writelines(lines)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--base-url", default=os.getenv("EVAL_API_BASE_URL", "http://127.0.0.1:5000"))
    parser.add_argument("--cases", default=os.path.join(os.path.dirname(__file__), "agent_intent_cases.jsonl"))
    parser.add_argument("--out", default=os.path.join(os.path.dirname(__file__), "report.md"))
    args = parser.parse_args()

    results = eval_agent_intent(args.base_url, args.cases)
    summary = _summarize(results)
    _write_report_md(args.out, args.base_url, summary, results)

    print(f"[eval] wrote {args.out}")
    print(f"[eval] pass_rate={summary['pass_rate']:.2%} p50={summary['latency_ms_p50']}ms p95={summary['latency_ms_p95']}ms")


if __name__ == "__main__":
    main()

