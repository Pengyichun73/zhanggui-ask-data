import argparse
import ast
from collections import Counter
import hashlib
import json
from pathlib import Path
import subprocess


ROOT = Path(__file__).resolve().parents[1]
MODULES = {
    "M0": ("基础运行", ["app.py"]),
    "M1": ("账号与权限", ["routes/auth.py"]),
    "M2": ("商品目录与管理", ["routes/catalog.py", "routes/catalog_management.py"]),
    "M3": ("知识资料与入库", ["routes/knowledge.py", "routes/knowledge_uploads.py"]),
    "M4": ("文档恢复", ["routes/knowledge_recovery.py"]),
    "M5": ("经营问数", ["routes/analytics.py"]),
    "M6": ("会话与任务", ["routes/platform.py", "routes/workspace_intelligence.py"]),
    "M7": ("客服办理", []),
    "M8": ("管理治理", ["routes/admin.py", "routes/admin_reading.py", "routes/admin_proposals.py"]),
    "M9": ("MCP 接入", ["routes/mcp.py", "routes/mcp_external.py"]),
    "M10": ("媒体交付", ["media_router.py"]),
}
AI_CASES = {
    "rag": [
        ("linked-answer", "从已发布且绑定商品的资料动态取题，回答并核对引用。"),
        ("missing-evidence", "针对资料未覆盖的参数提问，明确不足，不编造。"),
        ("ambiguous-model", "省略型号提出操作问题，返回澄清而非跨型号步骤。"),
        ("revision-scope", "引用必须属于所选商品当前发布修订。"),
        ("multi-goal", "对同一手册提出两个有依据的问题，逐项覆盖。"),
        ("timeout", "受控提供方超时保留错误状态，不冒充正常模型完成。"),
    ],
    "catalog": [
        ("single-product", "基于真实 SKU 的具体规格提出咨询。"),
        ("compare", "动态选择同类别且都有证据的共同属性，核对对比结果。"),
        ("unbound-document", "未绑定资料不得进入所选商品引用。"),
        ("requirement", "需求只映射目录中存在的类目、品牌与属性。"),
    ],
    "analytics": [
        ("deterministic", "批准口径走确定性路径，与独立参考 SQL 对账。"),
        ("model", "模型生成只读 SQL，核对最终执行 SQL 与结果。"),
        ("unsupported-time", "不支持的时间条件明确拒绝，不返回正常完成。"),
        ("write-denied", "拒绝修改、删除等 SQL。"),
        ("scope", "拒绝未授权表列，不扩大查询范围。"),
        ("non-monetary", "MCP 金额请求在 SQL 执行前拒绝。"),
    ],
    "service": [
        ("order-logistics", "在真实本人订单授权范围查询订单与物流。"),
        ("multi-goal", "同时提出订单、物流与售后资格问题，保留各目标。"),
        ("resume", "缺少必需信息时等待输入，补充后续接同一 case。"),
        ("boundary", "拒绝越权及业务写入，缺订单号也不得先索取更多信息。"),
    ],
    "auto": [
        ("knowledge", "同一资料问题分别走显式知识模式和自动模式，对照能力与证据。"),
        ("catalog", "同一商品问题分别走商品上下文与自动模式，对照适用范围。"),
        ("analytics", "同一问数问题显式与自动模式结果一致。"),
        ("service", "带 case 的客服问题显式与自动模式范围一致。"),
    ],
}


def literal(node, default=None):
    try:
        return ast.literal_eval(node)
    except (ValueError, TypeError):
        return default


def collect_routes():
    api = ROOT / "backend/src/zhanggui/api"
    records = []
    for module, (_, paths) in MODULES.items():
        for relative in paths:
            source = api / relative
            tree = ast.parse(source.read_text(encoding="utf-8-sig"))
            prefix = ""
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "APIRouter":
                    prefix = next((literal(item.value, "") for item in node.keywords if item.arg == "prefix"), "")
            for function in ast.walk(tree):
                if not isinstance(function, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    continue
                for decorator in function.decorator_list:
                    if not (isinstance(decorator, ast.Call) and isinstance(decorator.func, ast.Attribute)
                            and decorator.func.attr in {"get", "head", "post", "patch", "put", "delete", "api_route"} and decorator.args):
                        continue
                    local_path = literal(decorator.args[0])
                    if not isinstance(local_path, str):
                        continue
                    path = ("/api/v1" if relative.startswith("routes/") else "") + prefix + local_path
                    owner_module = "M7" if local_path.startswith("/service-cases") else module
                    methods = next((literal(item.value, []) for item in decorator.keywords if item.arg == "methods"), []) if decorator.func.attr == "api_route" else [decorator.func.attr.upper()]
                    for method in methods:
                        records.append({
                            "id": method + " " + path, "module": owner_module, "method": method, "path": path,
                            "source": source.relative_to(ROOT).as_posix(), "line": function.lineno,
                            "status": "pending", "evidence": [], "sample": None,
                            "write_effect": "read" if method in {"GET", "HEAD"} else "review_contract",
                            "required_checks": ["success", "invalid_input", "authorization_if_applicable"],
                            "permission_expectation": "按认证中间件、路由依赖与业务权限核对，不按 HTTP 方法推断权限。",
                            "expected": "符合当前请求/响应契约、业务结果正确，拒绝分支无额外副作用。",
                        })
    return sorted(records, key=lambda record: record["id"])


def protocol_catalog():
    base = ROOT / "backend/src/zhanggui/mcp"
    result = {}
    for filename, symbol, constructor in [("tools.py", "TOOLS", "ToolDefinition"),
                                          ("resources.py", "RESOURCES", "ResourceDefinition"),
                                          ("prompts.py", "PROMPTS", "PromptDefinition")]:
        tree = ast.parse((base / filename).read_text(encoding="utf-8-sig"))
        definition = next(node.value for node in tree.body if isinstance(node, ast.Assign)
                          and any(isinstance(target, ast.Name) and target.id == symbol for target in node.targets))
        entries = []
        for node in definition.elts:
            if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Name) or node.func.id != constructor:
                raise ValueError("Unexpected protocol declaration")
            values = {keyword.arg: literal(keyword.value) for keyword in node.keywords}
            name = literal(node.args[0]) if node.args else values.get("name")
            scope = literal(node.args[2]) if len(node.args) > 2 else values.get("scope")
            entries.append({"name": name, "scope": scope, **({"uri": values["uri"]} if "uri" in values else {}),
                            "status": "pending", "evidence": []})
        result[symbol.lower()] = entries
    return result


def build_inventory():
    routes = collect_routes()
    counts = Counter(record["module"] for record in routes)
    digest = hashlib.sha256()
    for directory in ["backend/src", "backend/migrations", "backend/resources"]:
        for source in sorted((ROOT / directory).rglob("*")):
            if source.is_file() and "__pycache__" not in source.parts and source.suffix != ".pyc":
                digest.update(source.relative_to(ROOT).as_posix().encode())
                digest.update(source.read_bytes().replace(b"\r\n", b"\n"))
    return {
        "schema_version": "backend-acceptance.v1", "status": "pending",
        "source_commit": subprocess.check_output(["git", "rev-parse", "HEAD"], cwd=ROOT, text=True).strip(),
        "source_sha256": digest.hexdigest(),
        "statuses": ["pending", "running", "passed", "failed", "blocked", "excluded"],
        "policy": {"real_data": True, "preserve_existing_records": True, "retain_labeled_demo_records": True,
                   "serial_ai": True, "max_attempts_per_case": 2, "reuse_historical_human_scores": False,
                   "wan_fault_injection": False, "public_deployment": False},
        "modules": [{"id": key, "name": value[0], "http_operations": counts[key], "status": "pending",
                     "evidence": [], "blockers": []} for key, value in MODULES.items()],
        "http_operation_count": len(routes), "http_operations": routes,
        "mcp": protocol_catalog(),
        "ai_cases": [{"id": group + "." + case_id, "group": group, "expected": expected,
                      "status": "pending", "attempts": [], "sample": None, "evidence": [],
                      "human_review": {key: None for key in ["factual_correctness", "evidence_support",
                                                             "scope_correctness", "refusal_and_boundary"]}}
                     for group, cases in AI_CASES.items() for case_id, expected in cases],
        "cross_cutting": [{"id": key, "status": "pending", "evidence": []} for key in
                          ["cache_consistency", "real_identity", "request_logging", "error_contract", "source_binding"]],
    }


def main():
    parser = argparse.ArgumentParser(description="从源码生成后端验收清单，不执行请求或赋予通过状态")
    parser.add_argument("--output", type=Path, default=ROOT / "evaluation/backend/acceptance-v1.json")
    parser.add_argument("--force", action="store_true")
    args = parser.parse_args()
    if args.output.exists() and not args.force:
        raise SystemExit("输出已存在；为防止覆盖验收记录，请指定新路径或显式 --force。")
    value = build_inventory()
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"http_operations": len(value["http_operations"]), "ai_cases": len(value["ai_cases"]),
                      "mcp": {key: len(items) for key, items in value["mcp"].items()}}, ensure_ascii=False))


if __name__ == "__main__":
    main()
