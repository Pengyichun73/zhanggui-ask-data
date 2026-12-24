import argparse
from collections import Counter
import json
from pathlib import Path
import subprocess


def collect_usage(lines, run_ids):
    counters = {kind: Counter() for kind in ["model", "embedding", "rerank"]}
    evidence = []
    seen = set()
    for line in lines:
        try:
            record = json.loads(line)
        except (ValueError, TypeError):
            continue
        if not isinstance(record, dict) or record.get("run_id") not in run_ids:
            continue
        event = record.get("event", "")
        parts = event.split(".")
        if len(parts) != 3 or parts[0] != "ai" or parts[1] not in counters or parts[2] not in {"started", "completed", "failed"}:
            continue
        identifier = (record.get("run_id"), record.get("span_id"), event, record.get("timestamp"))
        if identifier in seen:
            continue
        seen.add(identifier)
        counters[parts[1]][parts[2]] += 1
        evidence.append({key: record.get(key) for key in
                         ["run_id", "span_id", "event", "timestamp", "status_code", "duration_ms", "error_code"]})
    return {"schema_version": "backend-provider-observations.v1", "status": "pending",
            "scope": "只统计本批跟踪任务的提供方观测事件；started 是调用尝试，不是提供方计费确认。",
            "task_count": len(run_ids), "counts": {key: dict(value) for key, value in counters.items()},
            "events": evidence}


def main():
    parser = argparse.ArgumentParser(description="从本项目 Worker 日志提取本批任务的脱敏提供方调用证据")
    parser.add_argument("--report", type=Path, required=True)
    parser.add_argument("--container", default="zhanggui-offline-worker-1")
    parser.add_argument("--output", type=Path, required=True)
    arguments = parser.parse_args()
    report = json.loads(arguments.report.read_text(encoding="utf-8-sig"))
    if arguments.output.exists():
        raise SystemExit("输出已存在，请保留原证据并指定新路径。")
    if not report.get("tracked_run_ids") or not report.get("observed_until"):
        raise SystemExit("运行报告缺少任务清单或结束时间，拒绝按时间窗口猜测任务归属。")
    logs = subprocess.run(["docker", "logs", "--since", report["observed_at"], "--until", report["observed_until"],
                           arguments.container], capture_output=True, encoding="utf-8", errors="replace", timeout=45)
    if logs.returncode:
        raise SystemExit("无法读取 Worker 日志。")
    usage = collect_usage((logs.stdout + "\n" + logs.stderr).splitlines(), set(report["tracked_run_ids"]))
    usage["source_sha256"] = report.get("source_sha256")
    usage["status"] = "passed" if usage["events"] else "blocked"
    arguments.output.parent.mkdir(parents=True, exist_ok=True)
    arguments.output.write_text(json.dumps(usage, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"status": usage["status"], "counts": usage["counts"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
