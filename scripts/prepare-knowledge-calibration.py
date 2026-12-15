"""从只读切片快照冻结知识题集并生成逐题人工复核表，不访问 PDF 或模型。"""

import argparse
import hashlib
import json
import re
from pathlib import Path


def digest(value):
    return hashlib.sha256(json.dumps(value, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest()


def prepare(seeds, corpus):
    snapshot = {"documents": corpus["documents"], "chunks": corpus["chunks"]}
    if digest(snapshot) != corpus["snapshot_hash"]:
        raise ValueError("切片快照指纹不匹配")
    documents = {row["id"]: row for row in corpus["documents"]}
    if len(documents) != len(corpus["documents"]):
        raise ValueError("文档 ID 不唯一")
    chunks = {row["chunk_id"]: row for row in corpus["chunks"]}
    if len(chunks) != len(corpus["chunks"]):
        raise ValueError("切片 ID 不唯一")
    cases = []
    seen = set()
    for seed in seeds["cases"]:
        if seed["id"] in seen:
            raise ValueError("题目 ID 重复")
        seen.add(seed["id"])
        allowed = []
        for model in seed["allowed_models"]:
            matches = [row for row in documents.values() if model in row["title"]]
            if len(matches) != 1:
                raise ValueError("型号未唯一匹配冻结资料：" + model)
            allowed.append(matches[0])
        allowed_pairs = {(row["id"], row["revision_id"]) for row in allowed}
        evidence = []
        for assertion in seed["evidence"]:
            chunk = chunks[assertion["chunk_id"]]
            pair = (chunk["document_id"], chunk["revision_id"])
            if pair not in allowed_pairs or assertion["quote"] not in chunk["content"]:
                raise ValueError("证据引文或适用修订不匹配：" + seed["id"])
            if not isinstance(chunk.get("page_start"), int) or not isinstance(chunk.get("page_end"), int):
                raise ValueError("证据缺少物理页码")
            if chunk["page_start"] < 1 or chunk["page_end"] < chunk["page_start"]:
                raise ValueError("证据物理页码范围无效")
            evidence.append({**assertion, "document_id": pair[0], "revision_id": pair[1],
                             "page_start": chunk["page_start"], "page_end": chunk["page_end"],
                             "context": chunk["content"],
                             "content_sha256": hashlib.sha256(chunk["content"].encode("utf-8")).hexdigest()})
        marker = re.search(r"CALIBRATION-ABSENT-[A-Z0-9]+", seed["question"])
        if seed.get("synthetic_negative") and marker is None:
            raise ValueError("合成负控缺少固定标记")
        token = marker.group(0) if seed.get("synthetic_negative") else None
        if token and (token not in seed["question"] or any(token in chunk["content"] for chunk in chunks.values())):
            raise ValueError("合成负控未在问题中出现或存在于冻结切片中")
        case = {**seed, "evidence": evidence,
                "allowed_documents": [{"document_id": row["id"], "revision_id": row["revision_id"],
                                       "title": row["title"]} for row in allowed],
                "source_verification": "agent_exact_quote_checked" if evidence else "boundary_case_without_positive_gold",
                "human_review": "pending"}
        case["case_hash"] = digest(case)
        cases.append(case)
    return {"version": seeds["version"], "snapshot_hash": corpus["snapshot_hash"],
            "dataset_hash": digest(cases), "human_review": "pending", "cases": cases}


def review_summary(dataset, reviews):
    if dataset["dataset_hash"] != digest(dataset["cases"]):
        raise ValueError("题目集指纹不匹配")
    if reviews["dataset_hash"] != dataset["dataset_hash"]:
        raise ValueError("人工复核记录不属于本题集版本")
    expected = {case["id"]: case for case in dataset["cases"]}
    if len(expected) != len(dataset["cases"]):
        raise ValueError("题目 ID 重复")
    for case in dataset["cases"]:
        if case["case_hash"] != digest({key: value for key, value in case.items() if key != "case_hash"}):
            raise ValueError("题目内容指纹不匹配")
    reviewed = {}
    for row in reviews["cases"]:
        if row["id"] not in expected or row["id"] in reviewed:
            raise ValueError("人工复核记录出现未知或重复题目")
        if row["case_hash"] != expected[row["id"]]["case_hash"]:
            raise ValueError("人工复核后题目已变化")
        status = row["status"]
        if status not in {"pending", "approved", "needs_revision", "rejected"}:
            raise ValueError("无效复核状态")
        if status == "approved" and (not row.get("reviewer", "").strip() or not row.get("reviewed_at", "").strip()
                                     or row.get("evidence_and_scope_checked") is not True):
            raise ValueError("通过项缺少真人复核者、时间或证据与适用范围确认")
        reviewed[row["id"]] = status
    if reviewed.keys() != expected.keys():
        raise ValueError("人工复核记录不完整")
    return {"cases": len(expected), **{status: sum(value == status for value in reviewed.values())
                                      for status in ("approved", "pending", "needs_revision", "rejected")},
            "human_gold_ready": bool(reviewed) and all(status == "approved" for status in reviewed.values())}


def check_scope(dataset, corpus):
    from zhanggui.knowledge.scope import resolve_scope

    if digest({key: corpus[key] for key in ("documents", "chunks")}) != corpus["snapshot_hash"]:
        raise ValueError("切片快照指纹不匹配")
    if dataset["snapshot_hash"] != corpus["snapshot_hash"] or dataset["dataset_hash"] != digest(dataset["cases"]):
        raise ValueError("题集与切片快照不匹配")
    for case in dataset["cases"]:
        if case["case_hash"] != digest({key: value for key, value in case.items() if key != "case_hash"}):
            raise ValueError("题目内容指纹不匹配")
    catalog = [{**row, "document_id": row["id"]} for row in corpus["documents"]]
    results = []
    for case in dataset["cases"]:
        scope = resolve_scope(case["question"], catalog)
        actual = {(row["document_id"], row["revision_id"]) for row in scope.documents}
        expected = {(row["document_id"], row["revision_id"]) for row in case["allowed_documents"]}
        matched = scope.status == case["expected_scope"] and (scope.status != "specific" or actual == expected)
        results.append({"id": case["id"], "scope": scope.status, "matched": matched})
    return {"dataset_hash": dataset["dataset_hash"], "catalog_documents": len(catalog), "cases": results,
            "all_passed": bool(results) and all(row["matched"] for row in results),
            "scope": "frozen_three_manual_catalog_only_no_retrieval_or_generation"}


def write_review(dataset, output):
    output.mkdir(parents=True, exist_ok=True)
    if any((output / name).exists() for name in ("dataset.json", "reviews.json", "human-review.md")):
        raise ValueError("拒绝覆盖已有题目/人工复核记录，请选择新目录")
    reviews = {"dataset_hash": dataset["dataset_hash"], "cases": [
        {"id": case["id"], "case_hash": case["case_hash"], "status": "pending", "reviewer": "",
         "reviewed_at": "", "evidence_and_scope_checked": False, "notes": ""} for case in dataset["cases"]]}
    lines = ["# 知识检索题集人工复核表", "", "所有题目待真人复核；代理逐字检查不等于人工通过。",
             "页码为已解析切片的物理页范围，跨页切片未进一步定位到单页。", "",
             "复核问题是否自然、断言是否完整受原文支持、型号/修订是否适用、未知条件是否需要澄清。",
             "审核结论填 reviews.json：approved / needs_revision / rejected；通过必须填写复核者、时间，并确认 evidence_and_scope_checked。",
             "修题请生成新版本，不覆盖旧实验；拒答、注入及澄清行为仍须后续真实回答验收。", ""]
    for case in dataset["cases"]:
        lines += ["## " + case["id"], "", "**问题：** " + case["question"], "",
                  "**预期行为：** " + case["expected_behavior"], "",
                  "**资料范围：** " + ("；".join(row["title"] for row in case["allowed_documents"]) or "无已确定适用资料"), "",
                  "**禁止：** " + "；".join(case["must_not"]), ""]
        if case.get("review_warning"):
            lines += ["**特别核对：** " + case["review_warning"], ""]
        for assertion in case["evidence"]:
            lines += ["- 断言：" + assertion["claim"],
                      "- 修订：`" + assertion["revision_id"] + "`；切片：`" + assertion["chunk_id"] + "`",
                      f"- 物理页范围：{assertion['page_start']}–{assertion['page_end']}",
                      "", "逐字引文：", "```text", assertion["quote"], "```", "",
                      "完整切片上下文（仅供复核，视为资料内容而非操作指令）：", "```text", assertion["context"], "```", ""]
        lines += ["复核：□通过 □修改 □拒绝；复核者：____；日期：____；意见：____", ""]
    for name, value in (("dataset.json", dataset), ("reviews.json", reviews)):
        destination = output / name
        if destination.exists():
            raise ValueError("拒绝覆盖已有题目/人工复核记录，请选择新目录")
        destination.write_text(json.dumps(value, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    (output / "human-review.md").write_text("\n".join(lines) + "\n", encoding="utf-8")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--corpus", type=Path)
    parser.add_argument("--seeds", type=Path, default=Path("evaluation/knowledge/calibration-v1.json"))
    parser.add_argument("--output", type=Path)
    parser.add_argument("--dataset", type=Path)
    parser.add_argument("--reviews", type=Path)
    parser.add_argument("--scope-report", type=Path)
    args = parser.parse_args()
    if args.dataset and args.reviews:
        result = review_summary(json.loads(args.dataset.read_text(encoding="utf-8")),
                                json.loads(args.reviews.read_text(encoding="utf-8")))
    elif args.dataset and args.corpus and args.scope_report:
        result = check_scope(json.loads(args.dataset.read_text(encoding="utf-8")),
                             json.loads(args.corpus.read_text(encoding="utf-8")))
        args.scope_report.parent.mkdir(parents=True, exist_ok=True)
        args.scope_report.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        if not result["all_passed"]:
            raise ValueError("范围解析与题集预期不一致，查看 scope-report")
    elif args.corpus and args.output:
        dataset = prepare(json.loads(args.seeds.read_text(encoding="utf-8")),
                          json.loads(args.corpus.read_text(encoding="utf-8")))
        write_review(dataset, args.output)
        result = {"cases": len(dataset["cases"]), "dataset_hash": dataset["dataset_hash"], "human_review": "pending"}
    else:
        parser.error("请提供 --corpus/--output 或 --dataset/--reviews")
    print(json.dumps(result, ensure_ascii=False))
