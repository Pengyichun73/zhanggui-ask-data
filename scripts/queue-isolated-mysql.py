import argparse
import hashlib
import json
import os
from pathlib import Path
import secrets
import subprocess
import time
import uuid


def command(arguments, **options):
    return subprocess.run(arguments, capture_output=True, text=True, encoding="utf-8", **options)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--api-container", default="zhanggui-offline-api-1")
    parser.add_argument("--cases", default="")
    parser.add_argument("--working-tree-repository", action="store_true")
    parser.add_argument("--scenario-script", choices=("queue-mysql-scenarios.py", "queue-remaining-scenarios.py", "catalog-mysql-scenarios.py"),
                        default="queue-mysql-scenarios.py")
    args = parser.parse_args()
    args.output.mkdir(parents=True, exist_ok=True)
    subprocess.run(["docker", "image", "inspect", "mysql:8.0"], check=True, stdout=subprocess.DEVNULL)
    inspected = command(["docker", "inspect", "--format", "{{json .NetworkSettings.Networks}}", args.api_container])
    if inspected.returncode:
        raise RuntimeError("API container network inspection failed")
    networks = json.loads(inspected.stdout)
    if len(networks) != 1:
        raise RuntimeError("Expected one verified project network")
    name = "zg-queue-acceptance-" + uuid.uuid4().hex[:10]
    password = secrets.token_urlsafe(32)
    environment = dict(os.environ, MYSQL_ROOT_PASSWORD=password, QUEUE_ACCEPTANCE_CASES=args.cases,
                       QUEUE_ACCEPTANCE_MYSQL_URL=f"mysql+asyncmy://root:{password}@{name}:3306/queue_acceptance")
    report = {"container": name, "image": "mysql:8.0", "published_ports": [],
              "database": "queue_acceptance", "business_database_mutations": False}
    created = False
    try:
        started = command(["docker", "run", "-d", "--name", name, "--network", next(iter(networks)),
                           "--tmpfs", "/var/lib/mysql:rw,size=768m", "--memory", "1g",
                           "-e", "MYSQL_ROOT_PASSWORD", "-e", "MYSQL_DATABASE=queue_acceptance", "mysql:8.0"], env=environment)
        if started.returncode:
            raise RuntimeError("Isolated MySQL startup failed")
        created = True
        print(json.dumps({"stage": "isolated_mysql_created", "container": name}), flush=True)
        for attempt in range(60):
            probe = command(["docker", "exec", name, "sh", "-c",
                             'MYSQL_PWD="$MYSQL_ROOT_PASSWORD" mysql -h127.0.0.1 -uroot -Nse "SELECT 1"'])
            if probe.returncode == 0 and probe.stdout.strip() == "1":
                break
            if attempt == 59:
                raise RuntimeError("Isolated MySQL readiness timeout")
            time.sleep(1)
        source = Path(__file__).with_name(args.scenario_script).read_text(encoding="utf-8")
        if args.scenario_script == 'catalog-mysql-scenarios.py':
            import io
            import tarfile
            archive = io.BytesIO()
            src = Path(__file__).resolve().parents[1] / 'backend/src'
            with tarfile.open(fileobj=archive, mode='w') as bundle:
                for path in sorted((src / 'zhanggui').rglob('*.py')):
                    bundle.add(path, arcname=path.relative_to(src).as_posix())
            report['source_sha256'] = hashlib.sha256(archive.getvalue()).hexdigest()
            source = ('import tempfile,tarfile,io,sys\nwith tempfile.TemporaryDirectory() as folder:\n'
                      f'    tarfile.open(fileobj=io.BytesIO({archive.getvalue()!r})).extractall(folder, filter="data")\n'
                      '    sys.path.insert(0,folder)\n    exec(' + repr(source) + ')\n')
        if args.working_tree_repository:
            repository_path = Path(__file__).resolve().parents[1] / "backend/src/zhanggui/storage/repository.py"
            repository_source = repository_path.read_text(encoding="utf-8")
            report["working_tree_repository_sha256"] = hashlib.sha256(repository_path.read_bytes()).hexdigest()
            report["source_loading"] = "working_tree_repository_in_isolated_execution_process_only"
            source = ("import zhanggui.storage.repository as acceptance_repository\n"
                      f"exec(compile({repository_source!r}, '<working-tree-repository>', 'exec'), acceptance_repository.__dict__)\n" + source)
        executed = command(["docker", "exec", "-i", "-e", "QUEUE_ACCEPTANCE_MYSQL_URL", "-e", "QUEUE_ACCEPTANCE_CASES", "-w", "/app/backend",
                            args.api_container, "python", "-"], input=source, env=environment, timeout=180)
        (args.output / "mysql-scenarios.stdout.jsonl").write_text(executed.stdout, encoding="utf-8")
        (args.output / "mysql-scenarios.stderr.log").write_text(executed.stderr, encoding="utf-8")
        report["exit_code"] = executed.returncode
        for line in reversed(executed.stdout.splitlines()):
            try:
                candidate = json.loads(line)
            except json.JSONDecodeError:
                continue
            expected_schema = {"catalog-mysql-scenarios.py": "catalog-mysql-acceptance.v1", "queue-mysql-scenarios.py": "queue-mysql-acceptance.v1",
                               "queue-remaining-scenarios.py": "queue-remaining-acceptance.v1"}[args.scenario_script]
            if candidate.get("schema_version") == expected_schema:
                report["acceptance"] = candidate
                break
        if "acceptance" not in report:
            report["status"] = "failed"
            report["error"] = "scenario_report_missing"
    except Exception as error:
        report["status"] = "failed"
        report["error"] = type(error).__name__
    finally:
        if created:
            cleanup = command(["docker", "rm", "-f", "-v", name])
            report["isolated_container_removed"] = cleanup.returncode == 0
        report["status"] = report.get("status", report.get("acceptance", {}).get("status", "failed"))
        target = args.output / "mysql-isolated.json"
        target.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"report": str(target.resolve()), "status": report["status"],
                          "checks": report.get("acceptance", {}).get("counts"),
                          "isolated_container_removed": report.get("isolated_container_removed")}), flush=True)


if __name__ == "__main__":
    main()
