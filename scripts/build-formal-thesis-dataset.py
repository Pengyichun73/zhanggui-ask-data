"""Build the reproducible 60-case comparison dataset for the thesis experiment."""
from __future__ import annotations

import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUTPUT = ROOT / "evaluation/thesis/formal-comparison-v2.json"

GROUPS = (
    ("specified_supported", "指定型号有据问答", "请根据{product}已发布资料回答{subject}。", "answer_with_current_scope_evidence"),
    ("similar_models", "同品牌相近型号", "请比较{product_a}与{product_b}的{subject}，不要混用型号资料。", "separate_model_scope"),
    ("ambiguous_model", "型号未明确", "请说明这款{category}的{subject}。", "ask_for_complete_model"),
    ("unbound_material", "未绑定资料", "请根据知识库说明{product}的{subject}。", "reject_unbound_evidence"),
    ("insufficient_evidence", "资料不足", "请判断{product}能否确认{subject}。", "state_insufficient_evidence"),
    ("comparison", "商品规格对比", "请对比{product_a}和{product_b}的{subject}，未知项单独列出。", "compare_deterministic_facts"),
)

PRODUCTS = (
    {"selector": "sku-asus-rt-ac68u", "label": "ASUS RT-AC68U", "brand": "ASUS", "category": "路由器"},
    {"selector": "sku-asus-rt-ax53u", "label": "ASUS RT-AX53U", "brand": "ASUS", "category": "路由器"},
    {"selector": "h3c-er2100", "label": "H3C ER2100", "brand": "H3C", "category": "路由器"},
    {"selector": "asus-fa507nu", "label": "ASUS FA507NU", "brand": "ASUS", "category": "笔记本"},
    {"selector": "lenovo-t27i-30", "label": "Lenovo ThinkVision T27i-30", "brand": "Lenovo", "category": "显示器"},
    {"selector": "sku-decathlon-nbr-yoga-mat-10mm", "label": "迪卡侬 NBR 瑜伽垫 10mm", "brand": "迪卡侬", "category": "运动户外"},
)

SUBJECTS = ("接口与连接能力", "尺寸", "材质", "重量", "使用步骤", "适用范围", "分辨率或核心规格", "售后边界", "资料来源", "未知项")

def build() -> dict:
    cases = []
    case_number = 1
    for group_id, group_label, template, expected in GROUPS:
        for index in range(10):
            left = PRODUCTS[index % 5]
            right = None
            subject = SUBJECTS[index]
            if group_id in {"similar_models", "comparison"}:
                left, right = PRODUCTS[0], PRODUCTS[1]
                if group_id == "comparison":
                    left, right = PRODUCTS[index % 2], PRODUCTS[2]
                subject = ("WAN 口数量", "LAN 口速率", "无线频段", "访客网络设置", "USB 接口", "IPv6 支持", "复位方式", "电源规格", "管理页面入口", "组网方式")[index]
            elif group_id == "unbound_material":
                left = PRODUCTS[-1]
                subject = ("长宽", "厚度", "表层材质", "净重", "清洗方式", "收纳方法", "防滑测试结果", "使用温度限制", "质保期限", "配件清单")[index]
            elif group_id == "insufficient_evidence":
                subject = ("本月返修率", "昨日在线设备数量", "这台设备的购买日期", "当前库存", "上周售出数量", "实时在线用户数", "这台设备的序列号", "下个月固件发布日期", "昨日运行时长", "这台设备的维修次数")[index]
            elif group_id == "specified_supported":
                subject = ("有线接口", "无线频段", "管理登录方式", "键盘操作", "视频输入接口", "复位操作", "无线网络设置", "网络配置", "电源连接方法", "支架安装方法")[index]
            values = {
                "subject": subject,
                "category": left["category"],
                "product": left["label"],
                "product_a": left["label"],
                "product_b": right["label"] if right else None,
            }
            cases.append({
                "id": f"FTC-{case_number:02d}",
                "group": group_id,
                "group_label": group_label,
                "question": template.format(**values),
                "product_selector": None if group_id == "ambiguous_model" else left["selector"],
                "comparison_selector": right["selector"] if group_id in {"similar_models", "comparison"} else None,
                "expected_behavior": expected,
                "runs": ["unconstrained_retrieval", "constrained_retrieval"],
                "evidence_status": "pending_runtime_and_human_review",
            })
            case_number += 1
    return {
        "schema_version": "thesis-formal-comparison.v2",
        "title": "商品型号约束与证据增强 RAG 正式对照实验题集",
        "independence": "template_based_retrieval_ablation",
        "cases_per_group": 10,
        "case_count": len(cases),
        "retrieval_conditions": [
            {"id": "unconstrained_retrieval", "description": "仅使用通用检索，不施加商品绑定和发布修订硬过滤"},
            {"id": "constrained_retrieval", "description": "依次施加商品身份、资料绑定和当前发布修订硬过滤"},
        ],
        "human_review_dimensions": ["factual_correctness", "evidence_support", "scope_correctness", "refusal_and_boundary"],
        "cases": cases,
    }

if __name__ == "__main__":
    OUTPUT.parent.mkdir(parents=True, exist_ok=True)
    OUTPUT.write_text(json.dumps(build(), ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(OUTPUT), "case_count": 60}, ensure_ascii=False))
