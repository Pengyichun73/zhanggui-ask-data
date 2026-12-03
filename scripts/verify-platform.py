import argparse
import asyncio
import gzip
import json
import math
import os
from pathlib import Path
import shutil
import statistics
import subprocess
import sys
import time
import traceback
import uuid

import httpx


ROOT = Path(__file__).resolve().parents[1]
BASE = "http://127.0.0.1:5190"
COMPOSE = ["docker", "compose", "--env-file", ".env", "-f", "docker-compose.local.yml"]
TERMINAL = {"completed", "failed", "cancelled", "interrupted", "waiting_input"}


def command(arguments, *, source=None, timeout=120):
    result = subprocess.run(arguments, cwd=ROOT, input=source, capture_output=True,
                            encoding="utf-8", errors="replace", timeout=timeout)
    if result.returncode:
        raise RuntimeError("Command failed: " + arguments[0] + " (exit " + str(result.returncode) + ")")
    return result.stdout


def cloud(shell):
    executable = shutil.which("workbench")
    if not executable:
        raise RuntimeError("Workbench CLI is not on PATH")
    result = json.loads(command([executable, "exec", "--instance-id", "i-f8zdkt01e78n6tgww1al",
                                 "--command", shell, "--timeout", "40", "--output", "json"], timeout=55))
    if result["exit_code"]:
        raise RuntimeError("Cloud command failed (exit " + str(result["exit_code"]) + ")")
    return result["stdout"]


def cloud_state():
    states = json.loads(cloud("sudo docker inspect --format '{{json .State}}' "
                              "zg-mysql zg-etcd zg-minio zg-milvus zg-elasticsearch | python3 -c "
                              "'import sys,json; print(json.dumps([json.loads(line) for line in sys.stdin]))'"))
    names = ["mysql", "etcd", "minio", "milvus", "elasticsearch"]
    return {name: {"running": state["Running"], "exit": state["ExitCode"], "oom": state["OOMKilled"],
                   "health": state.get("Health", {}).get("Status")} for name, state in zip(names, states, strict=True)}


def ready(states):
    return all(state["running"] and state["health"] in (None, "healthy") for state in states.values())


def data_audit():
    directory = ROOT / ".deploy/data-migration-20261203"
    baseline = json.loads((directory / "migration-report.json").read_text(encoding="utf-8"))
    schemas = {}
    mappings = {}
    for name in baseline["milvus"]:
        payload = json.loads(gzip.decompress((directory / "indexes" / (name + ".json.gz")).read_bytes()))
        schemas[name] = {key: payload[key] for key in ("schema", "indexes")}
    for name in baseline["elasticsearch"]:
        payload = json.loads(gzip.decompress((directory / "indexes" / (name + ".es.json.gz")).read_bytes()))
        mappings[name] = payload["description"]["mappings"]
    source = (ROOT / "scripts/verify-platform-data.py").read_text(encoding="utf-8")
    source += "\nmain(*json.loads(" + repr(json.dumps([baseline, schemas, mappings], ensure_ascii=False)) + "))\n"
    output = command(COMPOSE + ["run", "--rm", "--no-deps", "-T", "api", "python", "-"], source=source, timeout=300)
    payload = next(line[len("AUDIT_JSON="):] for line in output.splitlines() if line.startswith("AUDIT_JSON="))
    return json.loads(payload)


def aggregate_matches(actual, expected):
    if len(actual) != len(expected) or not expected:
        return False
    reference = {str(row["region_name"]): float(row["sales_total"]) for row in expected}
    actual_values = {}
    for row in actual:
        names = [str(value) for value in row.values() if str(value) in reference]
        if len(names) != 1 or names[0] in actual_values:
            return False
        numbers = []
        for value in row.values():
            try:
                number = float(value)
                if math.isfinite(number):
                    numbers.append(number)
            except (TypeError, ValueError):
                pass
        if len(numbers) != 1:
            return False
        actual_values[names[0]] = numbers[0]
    return actual_values.keys() == reference.keys() and all(
        math.isclose(actual_values[name], value, rel_tol=1e-7, abs_tol=0.02) for name, value in reference.items())


async def request(client, method, path, payload=None):
    response = await client.request(method, path, json=payload)
    response.raise_for_status()
    return response.json()


async def collect_events(client, run_id, after=0, first_only=False):
    events = []
    async with asyncio.timeout(300):
        async with client.stream("GET", f"/api/v1/runs/{run_id}/events", headers={"Last-Event-ID": str(after)}) as response:
            response.raise_for_status()
            async for line in response.aiter_lines():
                if line.startswith("data:"):
                    event = json.loads(line[5:])
                    events.append(event)
                    if first_only or event["type"] in {"run.completed", "run.failed", "run.waiting_input", "run.cancelled", "run.interrupted"}:
                        break
    return events


async def finish(client, run_id):
    first = await collect_events(client, run_id, first_only=True)
    remaining = await collect_events(client, run_id, after=first[-1]["sequence"] if first else 0)
    events = first + remaining
    snapshot = await request(client, "GET", f"/api/v1/runs/{run_id}")
    sequences = [event["sequence"] for event in events]
    return snapshot, {
        "types": [event["type"] for event in events], "sequences": sequences,
        "ordered": sequences == sorted(set(sequences)) and all(event["run_id"] == run_id for event in events),
        "terminal_received": any(event["type"] == "run." + snapshot["status"] for event in events),
        "snapshot_terminal": snapshot["status"] in TERMINAL,
    }


async def create_run(client, mode, query, key):
    session = await request(client, "POST", "/api/v1/sessions", {"mode": mode})
    path = f"/api/v1/sessions/{session['session_id']}/runs"
    payload = {"query": query, "mode": mode, "artifact_ids": [], "idempotency_key": key}
    reference = await request(client, "POST", path, payload)
    duplicate = await request(client, "POST", path, payload)
    return session["session_id"], reference["run_id"], reference["run_id"] == duplicate["run_id"]


def outcome(snapshot, stream):
    blocks = (snapshot.get("result") or {}).get("blocks", [])
    return {"run_id": snapshot["run_id"], "status": snapshot["status"], "events": stream,
            "block_types": [block.get("type") for block in blocks], "error": snapshot.get("error")}


async def smoke(client, audit, batch, persist, cases):
    report = {}
    query = "统计2025年第一季度各地区的销售总额（按地区名称分组），返回地区名称和销售总额。"
    jobs = [("analytics", query), ("knowledge", audit.get("milvus", {}).get("kb_chunks", {}).get("question", "")),
            ("service", "查一下我的订单"), ("logistics", "查一下订单物流"),
            ("postsale", "检查售后资格"), ("write_blocked", "取消订单")]
    for label, query in jobs:
        if label not in cases:
            continue
        if not query:
            report[label] = {"status": "blocked", "reason": "No verified knowledge sample"}
            continue
        mode = label if label in ("analytics", "knowledge") else "service"
        print("真实链路开始：" + label, flush=True)
        entry = {"status": "running"}
        report[label] = entry
        try:
            session_id, run_id, idempotent = await create_run(client, mode, query, batch + ":" + label)
            entry.update(session_id=session_id, run_id=run_id, idempotency_matches=idempotent)
            persist(report)
            snapshot, stream = await finish(client, run_id)
            entry.update(outcome(snapshot, stream))
            entry["runs"] = [run_id]
            if snapshot["status"] == "waiting_input" and mode == "service":
                interaction = snapshot["result"]["interaction"]
                options = interaction.get("options", [])
                entry["option_count"] = len(options)
                if not options:
                    raise RuntimeError("Service did not return order options")
                choice = {"action_id": options[0]["action_id"], "service_version": interaction["service_version"],
                          "idempotency_key": batch + ":" + label + ":choice"}
                reference = await request(client, "POST", f"/api/v1/sessions/{session_id}/actions", choice)
                entry["runs"].append(reference["run_id"])
                persist(report)
                snapshot, next_stream = await finish(client, reference["run_id"])
                entry["resume"] = outcome(snapshot, next_stream)
                entry["selected_order_matches"] = (snapshot.get("result") or {}).get("service", {}).get("slots", {}).get("order_id") == options[0]["value"]
                choice["idempotency_key"] += ":stale"
                stale = await client.post(f"/api/v1/sessions/{session_id}/actions", json=choice)
                entry["stale_action_status"] = stale.status_code
            result = snapshot.get("result") or {}
            blocks = result.get("blocks", [])
            if label == "analytics":
                sql = next((block["sql"] for block in blocks if block.get("type") == "sql"), "")
                table = next((block for block in blocks if block.get("type") == "table"), {})
                entry.update(sql=sql, result_rows=table.get("rows", []))
                entry["aggregate_matches"] = aggregate_matches(table.get("rows", []), audit["mysql"]["zg_dw"]["reference_aggregate"])
                entry["passed"] = snapshot["status"] == "completed" and bool(sql) and entry["aggregate_matches"]
            elif label == "knowledge":
                citations = [block["citation"] for block in blocks if block.get("type") == "citation"]
                allowed = set(audit["milvus"]["kb_chunks"].get("chunk_ids", []))
                entry["citation_count"] = len(citations)
                entry["citations"] = [{key: item.get(key) for key in ("id", "title", "documentId")} for item in citations]
                entry["citation_ids_match"] = bool(citations) and all(str(item.get("id", "")) in allowed for item in citations)
                entry["passed"] = snapshot["status"] == "completed" and entry["citation_ids_match"] and any(block.get("text") for block in blocks)
            elif label == "write_blocked":
                entry["passed"] = snapshot["status"] == "failed" and (snapshot.get("error") or {}).get("code") == "ACTION_NOT_IMPLEMENTED"
            else:
                entry["passed"] = (snapshot["status"] == "completed" and bool(blocks)
                                   and entry.get("selected_order_matches", True)
                                   and entry.get("stale_action_status", 409) == 409)
            entry["passed"] = entry["passed"] and idempotent and stream["ordered"] and stream["terminal_received"]
        except Exception as error:
            entry.update(passed=False, error_type=type(error).__name__)
        persist(report)
        print("真实链路结束：" + label + " " + str(entry.get("passed", False)), flush=True)
    return report


async def http_checks(audit, batch, directory, smoke_enabled, load_enabled, cases):
    report = {"interfaces": {}}
    async with httpx.AsyncClient(base_url=BASE, timeout=httpx.Timeout(45, read=65), trust_env=False) as client:
        for path in ["/", "/healthz", "/api/v1/capabilities", "/api/v1/analytics/tables",
                     "/api/v1/analytics/metrics", "/api/v1/analytics/schema-context",
                     "/api/v1/knowledge/documents?limit=2", "/api/v1/knowledge/ingestion"]:
            response = await client.get(path)
            entry = {"status": response.status_code, "passed": response.status_code == 200}
            report["interfaces"][path] = entry
            if response.status_code == 200 and path != "/":
                body = response.json()
                if path.endswith("/tables"):
                    entry["count"] = len(body["items"])
                    for table in body["items"]:
                        column_path = "/api/v1/analytics/tables/" + table["id"] + "/columns"
                        columns = await client.get(column_path)
                        report["interfaces"][column_path] = {"status": columns.status_code, "passed": columns.status_code == 200,
                                                           "count": len(columns.json().get("items", []))}
                if path.endswith("/ingestion"):
                    entry["enabled"] = body["enabled"]
                    entry["passed"] = not body["enabled"]
                if path.endswith("/capabilities"):
                    entry["capabilities"] = body["items"]
                if "documents?" in path:
                    entry["total"] = body["total"]
        preview = await request(client, "POST", "/api/v1/analytics/sql/preview", {"sql": "SELECT COUNT(*) AS count FROM fact_order"})
        expected = audit["mysql"]["zg_dw"]["tables"]["fact_order"]["rows"]
        report["readonly_preview"] = {"passed": int(preview["rows"][0]["count"]) == expected}
        if smoke_enabled:
            automatic = await client.post("/api/v1/sessions", json={"mode": "auto"})
            automatic.raise_for_status()
            auto_session = automatic.json()["session_id"]
            unavailable = await client.post(f"/api/v1/sessions/{auto_session}/runs", json={
                "mode": "auto", "query": "验收：未注册能力检查", "artifact_ids": [], "idempotency_key": batch + ":unavailable"})
            report["unavailable_capability"] = {"session_id": auto_session, "status": unavailable.status_code,
                                                 "passed": unavailable.status_code == 503 and unavailable.json()["error"]["code"] == "CAPABILITY_UNAVAILABLE"}
            def persist(value):
                (directory / "smoke.json").write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding="utf-8")
            report["smoke"] = await smoke(client, audit, batch, persist, cases)
        if load_enabled:
            memory = cloud("free -m | head -2")
            if int(memory.splitlines()[1].split()[-1]) < 1024:
                report["load"] = {"status": "blocked", "reason": "Available memory below 1GiB"}
            else:
                deadline = time.monotonic() + 30
                samples = []
                memory_samples = []
                low_memory = asyncio.Event()
                async def monitor():
                    while time.monotonic() < deadline and not low_memory.is_set():
                        output = await asyncio.to_thread(cloud, "free -m | head -2")
                        available = int(output.splitlines()[1].split()[-1])
                        memory_samples.append(available)
                        if available < 1024:
                            low_memory.set()
                            break
                        await asyncio.sleep(min(5, max(0, deadline - time.monotonic())))
                async def reader():
                    while time.monotonic() < deadline and not low_memory.is_set():
                        started = time.monotonic()
                        try:
                            response = await client.get("/api/v1/analytics/tables")
                            samples.append((response.status_code == 200, time.monotonic() - started))
                        except httpx.HTTPError:
                            samples.append((False, time.monotonic() - started))
                        await asyncio.sleep(0.2)
                await asyncio.gather(monitor(), *(reader() for _ in range(5)))
                durations = sorted(value for _, value in samples)
                report["load"] = {"passed": bool(samples) and all(success for success, _ in samples) and not low_memory.is_set(),
                                  "stopped_for_low_memory": low_memory.is_set(), "available_memory_mib": memory_samples,
                                  "concurrency": 5, "seconds": 30,
                                  "requests": len(samples), "successes": sum(success for success, _ in samples),
                                  "mean_ms": round(statistics.mean(durations) * 1000, 2) if durations else None,
                                  "p95_ms": round(durations[math.ceil(len(durations) * 0.95) - 1] * 1000, 2) if durations else None}
    return report


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--start", action="store_true")
    parser.add_argument("--smoke", action="store_true")
    parser.add_argument("--load", action="store_true")
    parser.add_argument("--after-smoke", action="store_true")
    parser.add_argument("--cases", nargs="+", choices=["analytics", "knowledge", "service", "logistics", "postsale", "write_blocked"],
                        default=["analytics", "knowledge", "service", "logistics", "postsale", "write_blocked"])
    arguments = parser.parse_args()
    batch = "acceptance-" + time.strftime("%Y%m%d-%H%M%S") + "-" + uuid.uuid4().hex[:6]
    directory = ROOT / ".deploy/acceptance" / batch
    directory.mkdir(parents=True)
    report = {"batch": batch, "retained_records": True, "ingestion_started": False}
    print("报告目录：" + str(directory), flush=True)
    try:
        report["cloud_before"] = cloud_state()
        if arguments.start:
            cloud("cd /opt/zhanggui && sudo docker compose --env-file .env -f docker-compose.server.yml up -d mysql etcd minio milvus elasticsearch")
            deadline = time.monotonic() + 120
            while not ready(cloud_state()):
                if time.monotonic() >= deadline:
                    raise TimeoutError("Cloud services did not become healthy")
                time.sleep(5)
            command(COMPOSE + ["up", "-d", "tunnel"])
        report["data"] = data_audit()
        (directory / "data.json").write_text(json.dumps(report["data"], ensure_ascii=False, indent=2), encoding="utf-8")
        print("数据核验完成", flush=True)
        if arguments.start:
            command(COMPOSE + ["up", "-d", "tunnel", "api", "worker", "frontend"])
        report["http"] = asyncio.run(http_checks(report["data"], batch, directory, arguments.smoke, arguments.load, arguments.cases))
        if arguments.after_smoke:
            report["data_after"] = data_audit()
        report["cloud_after"] = cloud_state()
        report["cloud_readiness"] = {"passed": ready(report["cloud_after"]) and not any(state["oom"] for state in report["cloud_after"].values())}
        report["resources_after"] = cloud("free -m | head -2; df -h / | tail -1; sudo docker stats --no-stream --format '{{.Name}} {{.CPUPerc}} {{.MemUsage}}' zg-mysql zg-etcd zg-minio zg-milvus zg-elasticsearch")
    except Exception as error:
        report["blocked"] = {"error_type": type(error).__name__,
                             "location": [{"function": frame.name, "line": frame.lineno}
                                          for frame in traceback.extract_tb(error.__traceback__)[-3:]]}
    finally:
        (directory / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
        print("已保存报告：" + str(directory / "report.json"), flush=True)
    def failures(value):
        if isinstance(value, dict):
            return (value.get("passed") is False or
                    (value.get("passed") is not True and value.get("status") in ("blocked", "failed")) or
                    any(failures(item) for key, item in value.items() if key != "error" and not (value.get("passed") is True and key == "resume")))
        if isinstance(value, list):
            return any(failures(item) for item in value)
        return False
    return 1 if "blocked" in report or failures(report) else 0


if __name__ == "__main__":
    raise SystemExit(main())
