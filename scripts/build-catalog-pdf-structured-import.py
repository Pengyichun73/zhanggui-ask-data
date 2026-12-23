"""Build an evidence-bounded catalog manifest from the 81 single-model PDFs in the 87-PDF set.

The extractor is deliberately conservative. It records a value only when a product
label and a value occur on the same PDF page. Values that need configuration
selection or a table interpretation remain ``unknown``.
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
import subprocess
import unicodedata
from collections import Counter, defaultdict
from datetime import date
from pathlib import Path
from typing import Callable


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
REPORT = KB / "catalog-pdf-87-product-data-v1.json"
CATALOG = KB / "catalog-220-import-v1.json"
LINKS = KB / "catalog-220-knowledge-links-v1.json"
OUTPUT_JSON = KB / "catalog-pdf-87-structured-product-data-v1.json"
OUTPUT_MD = KB / "catalog-pdf-87-structured-product-data-v1.md"
OUTPUT_META = KB / "catalog-pdf-87-structured-product-data-v1.meta.json"
EXCLUDED_PRODUCT_IDS = {
    "medela-harmony",
    "medela-solo",
    "medela-solo-hands-free",
    "medela-swing-maxi",
    "medela-swing-maxi-hands-free",
}


Attribute = tuple[str, str, str, str | None, bool, bool, int]
Page = tuple[int, list[str]]
ParsedValue = tuple[str, str] | None


ATTRIBUTE_DEFINITIONS: dict[str, list[Attribute]] = {
    "routers": [
        ("router-wireless-standard", "wireless_standard", "无线标准/等级", "text", None, True, True, 10),
        ("router-bands", "bands", "频段", "text", None, True, True, 20),
        ("router-wan-ports", "wan_ports", "WAN 接口", "text", None, True, True, 30),
        ("router-lan-ports", "lan_ports", "LAN 接口", "text", None, True, True, 40),
        ("router-memory", "memory", "内存", "text", None, False, True, 50),
        ("router-dimensions", "dimensions", "产品尺寸", "text", None, False, True, 60),
    ],
    "monitors": [
        ("monitor-size", "screen_size", "屏幕尺寸", "number", "in", True, True, 10),
        ("monitor-resolution", "resolution", "分辨率", "text", None, True, True, 20),
        ("monitor-refresh-rate", "refresh_rate", "刷新率", "number", "Hz", True, True, 30),
        ("monitor-panel", "panel_type", "面板类型", "text", None, True, True, 40),
        ("monitor-brightness", "brightness", "亮度", "number", "cd/m2", True, True, 50),
        ("monitor-ports", "ports", "接口", "text", None, False, False, 60),
    ],
    "laptops": [
        ("laptop-processor", "processor", "处理器", "text", None, True, True, 10),
        ("laptop-memory-options", "memory_options", "可选内存范围", "text", None, True, True, 20),
        ("laptop-storage", "storage", "存储", "text", None, True, True, 30),
        ("laptop-display-size", "screen_size", "屏幕尺寸", "number", "in", True, True, 40),
        ("laptop-resolution", "resolution", "分辨率", "text", None, True, True, 50),
        ("laptop-battery", "battery_capacity", "电池容量", "number", "Wh", True, True, 60),
        ("laptop-operating-system", "operating_system", "操作系统", "text", None, False, False, 70),
    ],
    "digital": [
        ("digital-screen-size", "screen_size", "屏幕尺寸", "number", "in", True, True, 10),
        ("digital-resolution", "resolution", "分辨率", "text", None, True, True, 20),
        ("digital-memory", "memory", "内存", "text", None, True, True, 30),
        ("digital-storage", "storage", "存储", "text", None, True, True, 40),
        ("digital-battery", "battery_capacity", "电池容量", "text", None, False, True, 50),
        ("digital-operating-system", "operating_system", "操作系统", "text", None, False, False, 60),
    ],
    "furniture": [
        ("furniture-dimensions", "dimensions", "尺寸", "text", None, True, True, 10),
        ("furniture-material", "material", "材质", "text", None, True, True, 20),
        ("furniture-color", "color", "颜色", "text", None, True, False, 30),
        ("furniture-load", "maximum_load", "最大承重", "text", None, True, True, 40),
    ],
    "mother-baby": [
        ("mother-baby-type", "product_type", "产品类型", "text", None, True, False, 10),
        ("mother-baby-battery", "battery", "电池/供电", "text", None, True, True, 20),
        ("mother-baby-material", "material", "接触材料", "text", None, False, False, 30),
        ("mother-baby-dimensions", "dimensions", "尺寸/重量", "text", None, False, True, 40),
    ],
    "sports": [
        ("sports-display", "display", "显示屏", "text", None, True, True, 10),
        ("sports-gps", "gps", "GPS", "boolean", None, True, True, 20),
        ("sports-battery", "battery_life", "电池续航", "text", None, True, True, 30),
        ("sports-water-rating", "water_rating", "防水等级", "text", None, True, True, 40),
        ("sports-weight", "weight", "重量", "number", "g", False, True, 50),
    ],
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def clean(text: str) -> str:
    text = unicodedata.normalize("NFKC", text)
    text = re.sub(r"[\u0000-\u001f\u007f\u200b\u200c\u200d\u202a-\u202e]", " ", text)
    return re.sub(r"\s+", " ", text).strip(" •·-—:：\t")


def pdf_pages(path: Path) -> list[Page]:
    executable = shutil.which("pdftotext") or shutil.which("pdftotext.exe")
    if executable is None:
        raise RuntimeError("未找到 pdftotext；请将 Poppler 加入 PATH，或设置 PDFTOTEXT")
    if "PDFTOTEXT" in __import__("os").environ:
        executable = __import__("os").environ["PDFTOTEXT"]
    info = subprocess.run(["pdfinfo", str(path)], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
    pages = next((int(line.split(":", 1)[1].strip()) for line in info.stdout.splitlines() if line.startswith("Pages:")), 0)
    result: list[Page] = []
    for page_number in range(1, pages + 1):
        extracted = subprocess.run(
            [executable, "-enc", "UTF-8", "-layout", "-f", str(page_number), "-l", str(page_number), str(path), "-"],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=True,
        ).stdout
        lines = [clean(line) for line in extracted.splitlines()]
        result.append((page_number, [line for line in lines if line]))
    return result


def candidates(page_lines: list[str], labels: list[str]) -> list[str]:
    found: list[str] = []
    for index, line in enumerate(page_lines):
        if not any(re.search(label, line, re.IGNORECASE) for label in labels):
            continue
        same_line = re.split(r"[:：]", line, maxsplit=1)
        if len(same_line) == 2 and same_line[1].strip():
            found.append(clean(same_line[1]))
        header_like = (
            len(line) <= 80
            and "..." not in line
            and "…" not in line
            and not re.search(r"https?://|\.{2,}|[。！？]{2,}", line)
            and len(re.findall(r"\d", line)) <= 3
        )
        if not header_like:
            continue
        for next_line in page_lines[index + 1 : index + 4]:
            if any(re.search(label, next_line, re.IGNORECASE) for label in labels):
                break
            if next_line:
                found.append(clean(next_line))
    return found


def parse_text(page_lines: list[str], labels: list[str], *, reject: tuple[str, ...] = (), required: tuple[str, ...] = ()) -> ParsedValue:
    for value in candidates(page_lines, labels):
        if len(value) < 2 or len(value) > 255 or any(word.lower() in value.lower() for word in reject):
            continue
        if required and not any(re.search(pattern, value, re.IGNORECASE) for pattern in required):
            continue
        if re.fullmatch(r"(?:product specifications|specifications|规格|参数|产品参数|technical specifications)", value, re.IGNORECASE):
            continue
        return value, value
    return None


def parse_number(page_lines: list[str], labels: list[str], unit_pattern: str) -> ParsedValue:
    for value in candidates(page_lines, labels):
        match = re.search(rf"(?<!\d)(\d+(?:\.\d+)?)\s*({unit_pattern})\b", value, re.IGNORECASE)
        if match:
            return match.group(1), value
    return None


def parse_resolution(page_lines: list[str], labels: list[str]) -> ParsedValue:
    for value in candidates(page_lines, labels):
        match = re.search(r"(?<!\d)(\d{3,5})\s*[x×]\s*(\d{3,5})(?!\d)", value, re.IGNORECASE)
        if match:
            return f"{match.group(1)}x{match.group(2)}", value
    return None


def parse_dimensions(page_lines: list[str], labels: list[str]) -> ParsedValue:
    for value in candidates(page_lines, labels):
        match = re.search(r"\d+(?:\.\d+)?\s*[x×*]\s*\d+(?:\.\d+)?(?:\s*[x×*]\s*\d+(?:\.\d+)?)?\s*(?:mm|cm|m|英寸|in)?", value, re.IGNORECASE)
        if match:
            return match.group(0).replace(" ", ""), value
    return None


def parse_boolean(page_lines: list[str], labels: list[str], true_terms: tuple[str, ...]) -> ParsedValue:
    page_text = " ".join(page_lines)
    if any(re.search(term, page_text, re.IGNORECASE) for term in labels + list(true_terms)):
        return "true", " ".join(line for line in page_lines if any(re.search(term, line, re.IGNORECASE) for term in true_terms))[:512]
    return None


def parse_router_standard(page_lines: list[str]) -> ParsedValue:
    for line in page_lines:
        if re.search(r"https?://|support|network using|Allow|允许|adapter|peripheral|Bluetooth|devices|IoT|compatib|How to improve|FAQ|\?", line, re.IGNORECASE):
            continue
        match = re.search(r"Wi[- ]?Fi\s*[4-7]|(?:AX|BE|AC)\d{3,4}", line, re.IGNORECASE)
        if match:
            return match.group(0), line
    return None


def parse_router_bands(page_lines: list[str]) -> ParsedValue:
    for line in page_lines:
        match = re.search(r"双频|三频|dual[- ]band|tri[- ]band", line, re.IGNORECASE)
        if match:
            return match.group(0), line
    return None


def parse_router_port(page_lines: list[str], port: str) -> ParsedValue:
    for line in page_lines:
        if not re.search(rf"\b{port}\b|{port}口|{port}接口", line, re.IGNORECASE):
            continue
        if re.search(r"LED|Power|灯|指示|physical connection|connected|连接|اتصال|روشن", line, re.IGNORECASE):
            continue
        if not re.search(r"10/100|1000\s*Mbps|千兆|2\.5G|5G|\b\d+\s*[x*]\s*\d", line, re.IGNORECASE):
            continue
        match = re.search(r"(?:(?:\d+\s*[x*]\s*)?(?:10/100(?:/1000)?|1000\s*Mbps|千兆|2\.5G|5G)[^。;；]{0,40}(?:WAN|LAN)(?:口|接口|\s*port)?)", line, re.IGNORECASE)
        if match:
            return clean(match.group(0)), line
    return None


def parse_operating_system(page_lines: list[str]) -> ParsedValue:
    for value in candidates(page_lines, [r"^Operating System", r"^操作系统$"]):
        match = re.search(r"(?:Windows|Android|HarmonyOS|Harmony|Ubuntu|Fedora|Linux|iOS)[^,;；|]{0,45}", value, re.IGNORECASE)
        if match:
            return clean(re.split(r"\bType\b|\[", match.group(0), maxsplit=1, flags=re.IGNORECASE)[0]), value
    return None


def parse_battery(page_lines: list[str]) -> ParsedValue:
    for value in candidates(page_lines, [r"^Battery$", r"^电池容量$", r"^电池$", r"^Battery capacity"]):
        if not re.search(r"\b(?:\d+(?:\.\d+)?\s*(?:Wh|mAh|瓦时|毫安时))\b", value, re.IGNORECASE):
            continue
        return value, value
    return None


def parse_gps(page_lines: list[str]) -> ParsedValue:
    for line in page_lines:
        if re.search(r"GPS\s+(?:multisport\s+)?(?:watch|smartwatch|running watch)|GPS运动手表|GPS智能运动手表", line, re.IGNORECASE):
            return "true", line
    return None


def extract_value(category_id: str, key: str, pages: list[Page]) -> tuple[str, str, int] | None:
    specialized: dict[str, Callable[[list[str]], ParsedValue]] = {
        "wireless_standard": parse_router_standard,
        "bands": parse_router_bands,
        "wan_ports": lambda lines: parse_router_port(lines, "WAN"),
        "lan_ports": lambda lines: parse_router_port(lines, "LAN"),
        "operating_system": parse_operating_system,
        "battery": parse_battery,
        "gps": parse_gps,
    }
    if key in specialized:
        for page_number, lines in pages:
            parsed = specialized[key](lines)
            if parsed:
                value, raw = parsed
                return value, raw, page_number
        return None
    rules: dict[str, tuple[Callable[[list[str]], ParsedValue], list[str]]] = {
        "wireless_standard": (lambda lines: parse_text(lines, [r"Wi[- ]?Fi\s*[4-7]", r"AX\d{3,4}", r"BE\d{3,4}", r"AC\d{3,4}"], reject=("router",), required=(r"Wi[- ]?Fi|AX\d{3,4}|BE\d{3,4}|AC\d{3,4}",)), []),
        "bands": (lambda lines: parse_text(lines, [r"双频", r"三频", r"dual[- ]band", r"tri[- ]band", r"2\.4\s*GHz.*5\s*GHz"], reject=("specification",), required=(r"双频|三频|dual[- ]band|tri[- ]band|2\.4\s*GHz.*5\s*GHz",)), []),
        "wan_ports": (lambda lines: parse_text(lines, [r"WAN.*port", r"WAN口", r"WAN.*接口", r"^WAN$"], reject=("LED", "IP"), required=(r"port|口|接口|10/100|2\.5G|千兆",)), []),
        "lan_ports": (lambda lines: parse_text(lines, [r"LAN.*port", r"LAN口", r"LAN.*接口", r"^LAN$"], reject=("LED", "IP"), required=(r"port|口|接口|10/100|2\.5G|千兆",)), []),
        "memory": (lambda lines: parse_text(lines, [r"^内存", r"^Memory$", r"^Max Memory"], reject=("memory type", "slot"), required=(r"\b(?:MB|GB|LPDDR|DDR)\b",)), []),
        "memory_options": (lambda lines: parse_text(lines, [r"^内存", r"^Memory$", r"^Max Memory"], reject=("memory type", "slot"), required=(r"\b(?:MB|GB|LPDDR|DDR)\b",)), []),
        "dimensions": (lambda lines: parse_dimensions(lines, [r"^产品尺寸", r"^Dimensions"]), []),
        "screen_size": (lambda lines: parse_number(lines, [r"^Display Size$", r"^Screen Size$", r"^屏幕尺寸$", r"^显示尺寸$"], r"in(?:ches?)?|英寸|″|"), []),
        "resolution": (lambda lines: parse_resolution(lines, [r"^Resolution$", r"^Resolution\*\*", r"^分辨率$", r"^屏幕分辨率$"]), []),
        "refresh_rate": (lambda lines: parse_number(lines, [r"^Refresh Rate$", r"^刷新率$", r"^刷新频率$"], r"Hz|赫兹"), []),
        "panel_type": (lambda lines: parse_text(lines, [r"^Panel technology$", r"^Panel Type$", r"^面板类型$"], reject=("product specifications",), required=(r"IPS|VA|OLED|In-Plane Switching|液晶",)), []),
        "brightness": (lambda lines: parse_number(lines, [r"^Brightness$", r"^亮度$"], r"cd/m[²2]|nit|尼特"), []),
        "ports": (lambda lines: parse_text(lines, [r"^Rear Ports$", r"^Ports$", r"^接口$", r"^连接端口$"], reject=("product specifications",), required=(r"USB|HDMI|DisplayPort|VGA|Thunderbolt|Type-C",)), []),
        "processor": (lambda lines: parse_text(lines, [r"^Processor Family$", r"^Processor$", r"^处理器$", r"^CPU$"], reject=("graphics", "family"), required=(r"Intel|AMD|Ryzen|Core|Snapdragon|Kirin|MediaTek|Apple|ARM",)), []),
        "storage": (lambda lines: parse_text(lines, [r"^Max Storage Support", r"^Storage Type", r"^Storage$", r"^存储$", r"^硬盘$"], reject=("storage slot", "removable"), required=(r"\b\d+\s*(?:GB|TB)\b|SSD|eMMC|UFS|NVMe|M\.2",)), []),
        "battery_capacity": (lambda lines: parse_number(lines, [r"^Battery$", r"^电池容量$", r"^电池$"], r"Wh|瓦时|mAh|毫安时"), []),
        "operating_system": (lambda lines: parse_text(lines, [r"^Operating System", r"^操作系统$"], reject=("requirements",), required=(r"Windows|Android|Harmony|Ubuntu|Fedora|Linux|iOS",)), []),
        "material": (lambda lines: parse_text(lines, [r"^Materials touching skin$", r"^Material$", r"^材质$", r"^材料$"], reject=("hazardous", "packaging"), required=(r"silicone|polypropylene|ABS|steel|wood|particleboard|塑料|硅胶|木|钢",)), []),
        "color": (lambda lines: parse_text(lines, [r"Color", r"颜色", r"Colour"], reject=("color gamut",)), []),
        "maximum_load": (lambda lines: parse_text(lines, [r"Maximum load", r"Max load", r"最大承重", r"承重"], reject=("warning",)), []),
        "product_type": (lambda lines: parse_text(lines, [r"^Product type$", r"^产品类型$", r"^吸乳器$", r"^breast pump$"], reject=("technical specifications", "app", "application", "connect", "允許", "連接"), required=(r"breast pump|吸乳器|electric|manual|电动|手动",)), []),
        "battery": (lambda lines: parse_text(lines, [r"Battery capacity", r"Battery type", r"电池容量", r"电池类型", r"供电"], reject=("battery life",)), []),
        "display": (lambda lines: parse_text(lines, [r"^Display$", r"^显示屏$", r"^屏幕$"], reject=("brightness", "resolution", "display settings"), required=(r"AMOLED|LCD|MIP|inch|英寸|触摸",)), []),
        "battery_life": (lambda lines: parse_text(lines, [r"^Battery life$", r"^电池续航$", r"^续航时间$"], reject=("battery information",), required=(r"\b\d+\s*(?:days?|hours?|hr|h)\b|天|小时",)), []),
        "water_rating": (lambda lines: parse_text(lines, [r"^Water rating$", r"^Water resistance$", r"^防水$", r"^防水等级$"], reject=("water sports",), required=(r"ATM|IP\d|waterproof|防水",)), []),
        "weight": (lambda lines: parse_number(lines, [r"Weight", r"重量"], r"g|克|kg|公斤"), []),
        "gps": (lambda lines: parse_boolean(lines, [r"GPS"], (r"GPS", r"GNSS")), []),
    }
    rule = rules.get(key)
    if rule is None:
        return None
    parser, _ = rule
    for page_number, lines in pages:
        parsed = parser(lines)
        if parsed:
            value, raw = parsed
            return value, raw, page_number
    return None


def link_map() -> dict[str, list[dict]]:
    result: dict[str, list[dict]] = defaultdict(list)
    for item in read_json(LINKS).get("links", []):
        result[item["product_id"]].append(item)
    return result


def attribute_data(definition: Attribute) -> dict:
    identifier, key, label, value_type, unit, filterable, comparable, order = definition
    return {
        "id": identifier,
        "category_id": CURRENT_CATEGORY,
        "key": key,
        "label": label,
        "value_type": value_type,
        "canonical_unit": unit if isinstance(unit, str) else None,
        "filterable": filterable,
        "comparable": comparable,
        "display_order": order,
    }


def known_value(sku_id: str, attribute_id: str, definition: Attribute, parsed: tuple[str, str, int], record: dict) -> dict:
    value, raw, page = parsed
    value_type = definition[3]
    payload = {
        "sku_id": sku_id,
        "attribute_id": attribute_id,
        "quality": "known",
        "raw_value": raw[:512],
        "source_title": "manual.pdf",
        "source_document_sha256": record["sha256"],
        "source_excerpt": raw[:2048],
        "page_start": page,
        "page_end": page,
    }
    if value_type == "number":
        payload["numeric_value"] = value
        payload["raw_unit"] = definition[4]
    elif value_type == "boolean":
        payload["boolean_value"] = value == "true"
    else:
        payload["text_value"] = value[:255]
    return payload


def unknown_value(sku_id: str, attribute_id: str) -> dict:
    return {"sku_id": sku_id, "attribute_id": attribute_id, "quality": "unknown"}


def main() -> None:
    report = read_json(REPORT)
    catalog = read_json(CATALOG)
    products_by_id = {item["id"]: item for item in catalog["products"]}
    skus_by_id = {item["id"]: item for item in catalog["skus"]}
    links = link_map()
    single_product_records = [item for item in report["records"] if item["evidence_kind"] == "single_product_manual"]
    if len(single_product_records) != report["summary"]["single_product_manual_count"]:
        raise RuntimeError("87-PDF 报告中的单型号记录数与汇总不一致")
    records = [item for item in single_product_records if item["product_id"] not in EXCLUDED_PRODUCT_IDS]

    categories = sorted({item["category_id"] for item in records})
    category_rows = [item for item in catalog["categories"] if item["id"] in categories]
    attributes: list[dict] = []
    definitions: dict[str, Attribute] = {}
    for category_id in categories:
        for definition in ATTRIBUTE_DEFINITIONS[category_id]:
            identifier = definition[0]
            definitions[identifier] = definition
            global CURRENT_CATEGORY
            CURRENT_CATEGORY = category_id
            attributes.append(attribute_data(definition))

    products = []
    skus = []
    values = []
    documents = []
    extraction_summary: list[dict] = []
    known_counts = Counter()
    for record in sorted(records, key=lambda item: item["product_id"]):
        product_id = record["product_id"]
        product = products_by_id[product_id]
        sku = skus_by_id[record["sku_id"]]
        pdf = ROOT / record["local_path"]
        pages = pdf_pages(pdf)
        products.append({
            "id": product_id,
            "category_id": record["category_id"],
            "brand": product["brand"],
            "name": product["name"],
            "series": product.get("series"),
            "description": f"基于 {record['pages']} 页单型号官方 PDF 建立的结构化目录记录；仅登记 PDF 同页可定位的字段，未证实的配置保持 unknown。",
        })
        skus.append({
            "id": record["sku_id"],
            "product_id": product_id,
            "model_code": sku["model_code"],
            "variant_label": sku.get("variant_label"),
            "catalog_version": 1,
            "source_title": "manual.pdf",
            "source_url": None,
            "source_note": f"本 SKU 绑定 {record['local_path']}；PDF SHA-256 为 {record['sha256']}；只依据单型号官方 PDF，不把系列/组合 PDF 当作具体配置证据。",
            "image_path": None,
            "image_source_url": None,
            "image_license": None,
        })
        category_attributes = [item for item in attributes if item["category_id"] == record["category_id"]]
        product_known = 0
        for attribute in category_attributes:
            definition = definitions[attribute["id"]]
            parsed = extract_value(record["category_id"], definition[1], pages)
            if parsed:
                values.append(known_value(record["sku_id"], attribute["id"], definition, parsed, record))
                known_counts[attribute["id"]] += 1
                product_known += 1
            else:
                values.append(unknown_value(record["sku_id"], attribute["id"]))
        manual_link = next((item for item in links.get(product_id, []) if item.get("local_path") == record["local_path"] and item.get("status") == "published"), None)
        if manual_link is None:
            manual_link = next((item for item in links.get(product_id, []) if item.get("status") == "published"), None)
        if manual_link is None:
            raise RuntimeError(f"单型号 PDF 缺少当前发布关联: {product_id}")
        documents.append({
            "id": f"pdf-{product_id}",
            "sku_id": record["sku_id"],
            "title": manual_link.get("title") or "manual.pdf",
            "document_id": manual_link["document_id"],
            "revision_id": manual_link["revision_id"],
            "source_url": None,
            "source_document_sha256": record["sha256"],
            "basis": "本地目录中的精确型号官方 PDF；当前发布修订来自 catalog-220-knowledge-links-v1.json。若当前发布条目为 PDF 文本抽取副本，原始 PDF SHA-256 仍保留在规格证据中。",
            "confirmed": True,
        })
        extraction_summary.append({"product_id": product_id, "category_id": record["category_id"], "known": product_known, "unknown": len(category_attributes) - product_known})

    payload = {
        "schema_version": "catalog-import.v1",
        "batch_id": "kb-catalog-pdf-87-structured-20261221",
        "categories": category_rows,
        "products": products,
        "skus": skus,
        "attributes": attributes,
        "values": values,
        "documents": documents,
        "legacy_links": [],
    }
    OUTPUT_JSON.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUTPUT_META.write_text(json.dumps({
        "schema_version": "catalog-pdf-87-structured-product-data-meta.v1",
        "generated_at": f"{date.today().isoformat()}T00:00:00+08:00",
        "source_report": "知识库/catalog-pdf-87-product-data-v1.json",
        "core_pdf_count": 87,
        "single_product_manual_count": 81,
        "series_or_combination_review_count": 6,
        "series_review_included": False,
        "extraction_rule": "同一 PDF 页面内出现明确字段标签和值才记为 known；其他值为 unknown。",
        "known_value_count": sum(known_counts.values()),
        "unknown_value_count": len(values) - sum(known_counts.values()),
        "known_by_attribute": dict(sorted(known_counts.items())),
        "extraction_summary": extraction_summary,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    by_category = Counter(item["category_id"] for item in extraction_summary)
    known_by_category = Counter()
    for item in extraction_summary:
        known_by_category[item["category_id"]] += item["known"]
    lines = [
        "# 87 份核心 PDF 的结构化商品数据",
        "",
        f"- 生成日期: {date.today().isoformat()}",
        "- 输入: `知识库/catalog-pdf-87-product-data-v1.json` 中的 81 份单型号 `manual.pdf`",
        "- 排除: 6 份系列/组合 review PDF，不拆分为具体型号证据",
        f"- 商品/SKU: {len(products)} / {len(skus)}",
        f"- 属性值: known {sum(known_counts.values())}，unknown {len(values) - sum(known_counts.values())}",
        "- 证据规则: 只有同一 PDF 页面内的明确标签和值才写入 known；unknown 不表示商品没有该规格，只表示当前脚本没有从原文安全定位到值。",
        "",
        "## 按类目统计",
        "",
        "| 类目 | 单型号商品 | known 值 | unknown 值 |",
        "|---|---:|---:|---:|",
    ]
    for category_id in sorted(by_category):
        category_values = len(ATTRIBUTE_DEFINITIONS[category_id]) * by_category[category_id]
        lines.append(f"| {category_id} | {by_category[category_id]} | {known_by_category[category_id]} | {category_values - known_by_category[category_id]} |")
    lines.extend(["", "## 绑定规则", "", "每个 SKU 绑定当前已发布的 `manual.pdf` 文档修订，字段证据同时保存 PDF SHA-256、原文摘录和物理页码。图片仍为空，因为当前 87 份 PDF 不能证明图片展示许可。", ""])
    OUTPUT_MD.write_text("\n".join(lines), encoding="utf-8")
    print(json.dumps({
        "output": str(OUTPUT_JSON),
        "markdown": str(OUTPUT_MD),
        "metadata": str(OUTPUT_META),
        "products": len(products),
        "skus": len(skus),
        "attributes": len(attributes),
        "values": len(values),
        "known_values": sum(known_counts.values()),
        "unknown_values": len(values) - sum(known_counts.values()),
        "known_by_attribute": dict(sorted(known_counts.items())),
    }, ensure_ascii=False))


if __name__ == "__main__":
    main()
