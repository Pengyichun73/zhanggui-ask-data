import argparse
import json
import math
import re
import sys
from collections import Counter
from pathlib import Path
from typing import Any


_IDENTIFIER = re.compile(r"^[A-Za-z0-9_:.-]{1,128}$")
_EVENT = re.compile(r"^[a-z][a-z0-9_.]{0,127}$")
_CODE = re.compile(r"^[A-Z][A-Z0-9_]{0,95}$")
_SOURCE = re.compile(r"^[A-Za-z0-9_./-]{1,200}$")
_SUMMARY_FIELDS = (
    "attempt", "model_calls", "input_tokens", "output_tokens", "total_tokens",
    "usage_calls", "missing_usage_calls", "duration_ms",
)


def failure_location(record: dict[str, Any], *, depth: int = 0) -> dict[str, Any] | None:
    exception = record.get("exception")
    if not isinstance(exception, dict):
        return None
    causes = exception.get("causes")
    if isinstance(causes, list) and causes and isinstance(causes[-1], dict):
        exception = causes[-1]
    error_type = exception.get("type")
    if not isinstance(error_type, str) or not _IDENTIFIER.fullmatch(error_type):
        return None
    locations = []
    frames = exception.get("frames")
    if isinstance(frames, list):
        for frame in frames[-8:]:
            if not isinstance(frame, dict) or not isinstance(frame.get("file"), str):
                continue
            filename = frame["file"].replace("\\", "/")
            filename = "zhanggui/" + filename.split("/zhanggui/", 1)[1] if "/zhanggui/" in filename else filename.rsplit("/", 1)[-1]
            function = frame.get("function")
            line = frame.get("line")
            if (
                _SOURCE.fullmatch(filename) and isinstance(function, str) and _IDENTIFIER.fullmatch(function)
                and isinstance(line, int) and not isinstance(line, bool) and line > 0
            ):
                locations.append({"file": filename, "line": line, "function": function})
    result: dict[str, Any] = {"type": error_type, "locations": locations}
    children = exception.get("children")
    if depth < 3 and isinstance(children, list):
        result["children"] = []
        for child in children[:4]:
            if isinstance(child, dict) and (location := failure_location({"exception": child}, depth=depth + 1)):
                result["children"].append(location)
    return result


def summarize(paths: list[Path], run_id: str | None, limit: int) -> dict[str, Any]:
    events: Counter[str] = Counter()
    errors: Counter[str] = Counter()
    executions: dict[tuple[str, str], dict[str, Any]] = {}
    invalid_lines = 0
    matched_lines = 0
    for path in paths:
        with path.open(encoding="utf-8-sig", errors="replace") as source:
            for line in source:
                if not line.strip():
                    continue
                try:
                    record = json.loads(line[line.index("{"):])
                except ValueError:
                    invalid_lines += 1
                    continue
                if not isinstance(record, dict):
                    invalid_lines += 1
                    continue
                event = record.get("event")
                if not isinstance(event, str) or not _EVENT.fullmatch(event):
                    invalid_lines += 1
                    continue
                current_run = record.get("run_id")
                if run_id is not None and current_run != run_id:
                    continue
                matched_lines += 1
                events[event] += 1
                code = record.get("error_code")
                if isinstance(code, str) and _CODE.fullmatch(code):
                    errors[code] += 1
                if not isinstance(current_run, str) or not _IDENTIFIER.fullmatch(current_run):
                    continue
                execution_id = record.get("execution_id")
                if not isinstance(execution_id, str) or not _IDENTIFIER.fullmatch(execution_id):
                    continue
                execution = executions.setdefault((current_run, execution_id), {
                    "run_id": current_run, "execution_id": execution_id, "events": 0,
                    "error_codes": set(), "failed_steps": set(),
                })
                execution["events"] += 1
                if location := failure_location(record):
                    execution["last_exception"] = location
                if isinstance(code, str) and _CODE.fullmatch(code):
                    execution["error_codes"].add(code)
                step_id = record.get("step_id")
                if record.get("status") == "error" and isinstance(step_id, str) and _IDENTIFIER.fullmatch(step_id):
                    execution["failed_steps"].add(step_id)
                if event == "ai.execution.summary":
                    execution["summary"] = {
                        key: record[key] for key in _SUMMARY_FIELDS
                        if key in record and (
                            record[key] is None or (
                                isinstance(record[key], (int, float)) and not isinstance(record[key], bool)
                                and (not isinstance(record[key], float) or math.isfinite(record[key]))
                            )
                        )
                    }
                    outcome = record.get("outcome")
                    if isinstance(outcome, str) and outcome in {"returned", "awaiting_input", "failed", "cancelled"}:
                        execution["summary"]["outcome"] = outcome
                if event in {"run.completed", "run.waiting_input", "run.cancelled", "run.failed", "run.lease_lost"}:
                    execution["last_run_event"] = event
    selected = list(executions.values())[-limit:]
    for execution in selected:
        execution["error_codes"] = sorted(execution["error_codes"])
        execution["failed_steps"] = sorted(execution["failed_steps"])
    return {
        "scope": "仅统计输入的本地日志快照；不代表全量成功率或模型质量。Token 合计可能仅覆盖部分调用。",
        "matched_lines": matched_lines, "invalid_or_unstructured_lines": invalid_lines,
        "event_counts": dict(events), "error_code_occurrences": dict(errors),
        "execution_count": len(executions), "executions": selected,
    }


def main() -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8")
    parser = argparse.ArgumentParser(description="汇总本地结构化日志，生成供维护和开发 Agent 使用的诊断摘要。")
    parser.add_argument("paths", type=Path, nargs="+")
    parser.add_argument("--run-id")
    parser.add_argument("--limit", type=int, default=20)
    arguments = parser.parse_args()
    if arguments.limit < 1:
        parser.error("--limit 必须大于零")
    if arguments.run_id is not None and not _IDENTIFIER.fullmatch(arguments.run_id):
        parser.error("--run-id 格式无效")
    try:
        result = summarize(arguments.paths, arguments.run_id, arguments.limit)
    except OSError:
        print("无法读取日志文件，请检查路径和权限。", file=sys.stderr)
        return 1
    print(json.dumps(result, ensure_ascii=False, indent=2, allow_nan=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
