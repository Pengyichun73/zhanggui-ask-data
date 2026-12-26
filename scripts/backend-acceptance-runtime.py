import argparse
from collections import Counter
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys


ROOT = Path(__file__).resolve().parents[1]


def source_digest():
    root = ROOT / "backend/src"
    digest = hashlib.sha256()
    for source in sorted(root.rglob("*.py")):
        digest.update(source.relative_to(root).as_posix().encode())
        digest.update(source.read_bytes().replace(b"\r\n", b"\n"))
    return digest.hexdigest()


def run_command(arguments, *, source=None, timeout=30):
    return subprocess.run(arguments, input=source, capture_output=True, encoding="utf-8", errors="replace", timeout=timeout, cwd=ROOT)


def main():
    parser = argparse.ArgumentParser(description="本机后端验收；默认复用已保存的真实应用会话，不保存账号密码")
    parser.add_argument("--container", default="zhanggui-offline-api-1")
    parser.add_argument("--inventory", type=Path, default=ROOT / "evaluation/backend/acceptance-v1.json")
    parser.add_argument("--output", type=Path, default=ROOT / ".deploy/backend-acceptance")
    parser.add_argument("--prompt-credentials", action="store_true")
    parser.add_argument("--end-session", action="store_true", help="验收后退出并删除保存的应用会话；默认保留至原有 8 小时有效期")
    parser.add_argument("--account-lifecycle", action="store_true", help="登录后完成 M1 演示账号、改密和头像闭环，最后停用新账号")
    parser.add_argument("--foundation-readonly", action="store_true", help="同一次真实登录执行 M2/M6/M8/M10 只读子集；不代表模块全部通过")
    parser.add_argument("--stage-b", action="store_true", help="执行阶段 B 演示商品写入、任务/SSE、治理与既有媒体；仅修改新演示记录")
    parser.add_argument("--service-readback", action="store_true", help="只读回读已完成的演示客服任务、owner 隔离与 SSE 续读")
    args = parser.parse_args()
    inputs = {"username": os.environ.get("BACKEND_ACCEPTANCE_USERNAME"),
              "password": os.environ.get("BACKEND_ACCEPTANCE_PASSWORD")}
    if args.prompt_credentials:
        if not sys.stdin.isatty():
            raise SystemExit("账号交互输入必须在本机终端执行，口令不接受管道输入。")
        inputs = {"username": input("验收应用账号：admin（回车使用） ").strip() or "admin",
                  "password": getpass("验收应用密码（不回显、不落盘）：")}
    if inputs["password"] and inputs["password"].startswith("{{") and inputs["password"].endswith("}}"):
        raise SystemExit("不能使用脱敏占位符作为应用密码，请通过 --prompt-credentials 安全输入。")
    inputs["end_session"] = args.end_session
    inputs["account_lifecycle"] = args.account_lifecycle
    inputs["foundation_readonly"] = args.foundation_readonly
    inputs["stage_b"] = args.stage_b
    inputs["service_readback"] = args.service_readback
    batch = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
    folder = args.output / batch
    folder.mkdir(parents=True, exist_ok=False)
    report = {"schema_version": "backend-acceptance-run.v1", "batch": batch, "status": "running",
              "source_commit": run_command(["git", "rev-parse", "HEAD"]).stdout.strip(),
              "source_sha256": source_digest(), "scope": "local_baseline_and_account_lifecycle" if args.account_lifecycle else "local_baseline_and_optional_real_http_login",
              "modules": {"M" + str(index): {"status": "pending", "evidence": []} for index in range(11)},
              "checks": [], "model_calls_executed": False, "public_deployment_executed": False}
    try:
        docker = run_command(["docker", "ps", "-a", "--filter", "label=com.docker.compose.project=zhanggui-offline",
                              "--format", "{{json .}}"])
        if docker.returncode:
            report["checks"].append({"id": "docker.engine", "status": "blocked", "reason": "docker_engine_unavailable"})
        else:
            report["containers"] = [{key: row.get(key) for key in ["Names", "Image", "State", "Status", "Ports"]}
                                    for line in docker.stdout.splitlines() if line.strip() for row in [json.loads(line)]]
            source = (ROOT / "scripts/backend-acceptance-probe.py").read_text(encoding="utf-8")
            source = (ROOT / "scripts/backend-acceptance-session.py").read_text(encoding="utf-8") + "\n" + source
            if args.account_lifecycle:
                source = (ROOT / "scripts/backend-acceptance-accounts.py").read_text(encoding="utf-8") + "\n" + source
            if args.foundation_readonly:
                source = (ROOT / "scripts/backend-acceptance-foundation.py").read_text(encoding="utf-8") + "\n" + source
            if args.stage_b:
                source = (ROOT / "scripts/backend-acceptance-stage-b.py").read_text(encoding="utf-8") + "\n" + source
            if args.service_readback:
                source = (ROOT / "scripts/backend-acceptance-service-readback.py").read_text(encoding="utf-8") + "\n" + source
            source += "\nasyncio.run(probe(" + repr(inputs) + "))\n"
            probe = run_command(["docker", "exec", "-i", "-w", "/app/backend", args.container,
                                 "python", "-c", "import sys; exec(sys.stdin.read())"], source=source, timeout=900 if args.stage_b else 600 if args.account_lifecycle or args.foundation_readonly else 240)
            marker = "BACKEND_ACCEPTANCE_RESULT="
            lines = [line[len(marker):] for line in probe.stdout.splitlines() if line.startswith(marker)]
            if probe.returncode or len(lines) != 1:
                report["checks"].append({"id": "runtime.probe", "status": "blocked", "reason": "container_probe_unavailable",
                                         "exit_code": probe.returncode})
            else:
                runtime = json.loads(lines[0])
                report["runtime"] = runtime
                stage_b = runtime.get("stage_b")
                if stage_b:
                    report["scope"] = stage_b["scope"]
                    report["model_calls_executed"] = stage_b["model_requests_attempted"] > 0
                    for module, status in stage_b["module_results"].items():
                        report["modules"][module].update(status=status, evidence=["runtime.stage_b"], scope=stage_b["scope"])
                foundation = runtime.get("foundation_readonly")
                if foundation:
                    report["scope"] = "authenticated_foundation_readonly_subset"
                    for module, status in foundation["module_results"].items():
                        report["modules"][module].update(status=status, evidence=["runtime.foundation_readonly"],
                                                        scope=foundation["scope"])
                lifecycle = runtime.get("account_lifecycle")
                if lifecycle:
                    report["modules"]["M1"] = {"status": lifecycle["status"], "evidence": ["runtime.account_lifecycle"],
                                               "scope": lifecycle["scope"]}
                report["checks"].extend(runtime["checks"])
                report["checks"].append({"id": "source.api", "status": "passed" if runtime["source_sha256"] == report["source_sha256"] else "failed"})
                inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
                expected = {operation["id"] for operation in inventory["http_operations"]}
                actual = set(runtime["http_operations"])
                report["checks"].append({"id": "openapi.source_parity", "status": "passed" if expected == actual else "failed",
                                         "missing": sorted(expected - actual), "unexpected": sorted(actual - expected)})
                for service in ["worker", "mcp"]:
                    target = next((row["Names"] for row in report["containers"] if row["Names"].endswith("-" + service + "-1")), None)
                    if not target:
                        report["checks"].append({"id": "source." + service, "status": "blocked", "reason": "container_missing"})
                        continue
                    digest_source = source.split("async def probe(inputs):")[0] + '\nprint(source_digest(Path("/app/backend/src")))\n'
                    result = run_command(["docker", "exec", "-i", target, "python", "-c", "import sys; exec(sys.stdin.read())"], source=digest_source)
                    report["checks"].append({"id": "source." + service,
                                             "status": "passed" if result.returncode == 0 and result.stdout.strip() == report["source_sha256"] else "failed"})
                if not runtime["real_identity_verified"]:
                    for module in report["modules"].values():
                        module.update(status="blocked", reason="真实应用身份未验证，不将内部依赖读取冒充业务闭环。")
    except (OSError, ValueError, subprocess.TimeoutExpired) as error:
        report["checks"].append({"id": "runner", "status": "blocked", "error_type": type(error).__name__})
    finally:
        counts = Counter(check["status"] for check in report["checks"])
        report["check_counts"] = dict(counts)
        report["status"] = "failed" if counts["failed"] else "blocked" if counts["blocked"] else "pending"
        report["note"] = "基线与单项检查通过不等于模块闭环通过；未执行的场景保持 pending。"
        (folder / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        review = {"schema_version": "backend-human-review.v1", "status": "pending", "batch": batch,
                  "answers": [], "instructions": "只为本批实际模型回答评分；没有模型调用时不能填写历史 pass。"}
        (folder / "human-review.json").write_text(json.dumps(review, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        mutations = report.get("runtime", {}).get("business_mutations", [])
        (folder / "mutations.json").write_text(json.dumps({"business_records": mutations, "temporary_credentials": [],
                                                           "note": "阶段 B 仅修改新建演示记录；账号停用，演示商品及终态任务保留，清理以逐条证据为准。" if args.stage_b else "M1 模式仅修改新建演示账号，保留停用记录；演示会话退出，主验收会话默认保留，--end-session 时退出；保留认证审计。" if args.account_lifecycle else
                                                                   "本入口不创建演示业务记录；默认保留真实应用会话供后续批次复用，--end-session 时退出。"}, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"report": str(folder / "report.json"), "status": report["status"], "checks": report["check_counts"]}, ensure_ascii=False))
        if args.account_lifecycle:
            print(json.dumps({"module_results": {"M1": report["modules"]["M1"]["status"]},
                              "mutations": str(folder / "mutations.json"),
                              "note": "M1 单模块结果独立于全后端汇总；其他未执行模块仍为 pending。"}, ensure_ascii=False))
        if args.stage_b:
            print(json.dumps({"module_results": {module: report["modules"][module]["status"] for module in ("M2", "M6", "M8", "M10")},
                              "mutations": str(folder / "mutations.json"),
                              "note": "本批证据不覆盖模块全部场景；未覆盖项保持 pending，功能关闭记录 blocked。"}, ensure_ascii=False))
    return 1 if report["status"] in {"failed", "blocked"} else 0


if __name__ == "__main__":
    sys.exit(main())
