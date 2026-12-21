"""Promote reviewed official-source captures into the local knowledge-base records."""

from __future__ import annotations

import csv
import hashlib
import json
import shutil
import subprocess
from datetime import date
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
KB = ROOT / "知识库"
RESEARCH = ROOT / ".deploy" / "official-source-research"
ACCESS_DATE = date.today().isoformat()

PRODUCTS = {
    "huawei-matepad-edge": {
        "category_id": "digital",
        "product_url": "https://consumer.huawei.com/cn/tablets/matepad-edge/specs/",
        "manual_url": "https://consumer-tkbdownload.huawei.com/ctkbfm/servlet/download/downloadServlet/H4sIAAAAAAAA_z1QwU7CQBT8lWYPRpMueW-7bbeeWHAJhKgYIHgz2-4CTaCQUjRoPOtBbyb-gn_gF4m_4ZYQD-8wmXnz5s0T2W5sOdqtLTknSHxiVg_FEQYOTvOFvdLLGnbHcqJ63qWu7EAbT5mZ9X4_vvav3_u3l5_3T3p6czukE4CTCbph4Hd1uVwVu-uhFzXwDtB_nNOsOGuszfRoPdDV3FnHaNLYBEBTzRLKgQmqsyCmIcNUT43OQm7cRpo_9oyT92Xz4IQRJDziYRMBgDtBVlpd5atilNeJD3QAHGraJ5t8VuhqW9a_MK44JqqNkoswEh1UAkQHJAOu5EWcdFgQMMkChi3eYopJHrdbiUAWChWiUu7WvV7kZvxfXlVu7SHhsby-JM9_9dYNkl0BAAA%3D.pdf",
        "pdf_capture": "huawei-matepad-edge-guide-pdf.pdf",
        "spec_capture": "huawei-matepad-edge-specs.txt",
        "guide_capture": "huawei-matepad-edge-guide.txt",
        "guide_title": "HUAWEI MatePad Edge 用户指南-(QXS-W00&W10&W20,HarmonyOS 6.1_01,zh-cn)",
        "scope": "官方指南覆盖 QXS-W00、QXS-W10、QXS-W20 及页面列出的 MatePad Edge 配置；不外推到其他 MatePad 系列型号。",
    },
    "huawei-matepad-pro-13-2-2025": {
        "category_id": "digital",
        "product_url": "https://consumer.huawei.com/cn/tablets/matepad-pro-13-2-2025/",
        "manual_url": "https://consumer-tkbdownload.huawei.com/ctkbfm/servlet/download/downloadServlet/H4sIAAAAAAAA_z1QzUrDQBh8lZBDUciGb3e_zY-nJm1CS_0p2JKjbJuNDbRJSVOlFc8K6k3wFTwI4klPvk2rj2FSisdhZr75Zm705UIVg9Vc6Uc61Q09zq-zPeQVTNKpOpWzGnaGXhR0tRNZqr6MtX6Ra5Sb7PfhY_P-pTFgYvv2rf08v27vP7ePd5unF3IQBT6JABoRhYZ3DGB0ZDHLs9XZuSZMuABqrCdknB2a8zjZp_VlOanSQNg4QklJwlAQFJwRCdIiLlJwVCIV3zlG6bobV_Ke19xdohYwizpWkwIAVoJxoWSZ5tkgrUtUtIscEGra0BfpZSbLZVHXa_tMWKHtgLCQYhgiDRG4Hfpu7XBbDrPswPYQfQwEDxjYPADkfito2SGydpV1JadpPPzfsyyWavfhfs-ep9_-AdWTbvpwAQAA.pdf",
        "pdf_capture": "huawei-matepad-pro-13-2-2025-guide-pdf.pdf",
        "guide_capture": "huawei-matepad-pro-13-2-2025-guide.txt",
        "guide_title": "HUAWEI MatePad Pro 13.2英寸 2025款 用户指南-(WEB-W00&W10&AL00,HarmonyOS 5.0_01,zh-cn)",
        "scope": "官方指南覆盖 WEB-W00、WEB-W10、AL00 及页面列出的 MatePad Pro 13.2 英寸 2025 款配置；不外推到其他年份或尺寸。",
    },
    "ruijie-rg-eg105g-v2": {
        "category_id": "routers",
        "product_url": "https://www-file.ruijie.com.cn/Fu/Article/d3046411-abda-4456-903c-b8d7c00970cd/v0/%E9%94%90%E6%8D%B7SMB%20%E6%98%93%E7%BD%91%E7%BB%9C%E7%B3%BB%E5%88%97%E5%AE%9E%E6%96%BD%E4%B8%80%E6%9C%AC%E9%80%9A/%E9%94%90%E6%8D%B7SMB%20%E6%98%93%E7%BD%91%E7%BB%9C%E7%B3%BB%E5%88%97%E5%AE%9E%E6%96%BD%E4%B8%80%E6%9C%AC%E9%80%9A/1230644467472531456.html",
        "text_capture": "ruijie-rg-eg105g-v2.txt",
        "title": "RG-EG105G V2 官方规格页",
        "scope": "官方页面明确对应 RG-EG105G V2；保存为官方网页资料，不视为用户手册或厂商 PDF。",
    },
}


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def pdf_pages(path: Path) -> int:
    process = subprocess.run(
        ["pdfinfo", "-enc", "UTF-8", str(path)],
        capture_output=True,
        encoding="utf-8",
        errors="replace",
        check=True,
    )
    for line in process.stdout.splitlines():
        if line.startswith("Pages:"):
            return int(line.split(":", 1)[1].strip())
    raise RuntimeError(f"PDF page count unavailable: {path}")


def source_path(product_id: str) -> Path:
    for path in KB.rglob("source.json"):
        if json.loads(path.read_text(encoding="utf-8")).get("product_id") == product_id:
            return path
    raise FileNotFoundError(product_id)


def write_web(path: Path, title: str, url: str, body: str, boundary: str) -> None:
    path.write_text(
        f"# {title}\n\n"
        "- 研究状态: `confirmed`\n"
        "- 来源类型: `official_web`\n"
        f"- 官方来源: {url}\n"
        f"- 访问日期: {ACCESS_DATE}\n"
        "- 资料边界: 本文件由官方网页正文整理为 Markdown，不是厂商原版 PDF。\n\n"
        "## 官方网页正文\n\n"
        f"{body.rstrip()}\n\n"
        "## 型号边界\n\n"
        f"{boundary}\n",
        encoding="utf-8",
    )


def main() -> None:
    promoted = []
    for product_id, details in PRODUCTS.items():
        metadata_path = source_path(product_id)
        metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        directory = metadata_path.parent
        metadata["official_product_url"] = details["product_url"]
        metadata["blocked"] = False
        metadata["block_reason"] = None
        if "pdf_capture" in details:
            capture = RESEARCH / "phase1-pdfs" / details["pdf_capture"]
            target = directory / "manual.pdf"
            shutil.copyfile(capture, target)
            digest = sha256(target)
            metadata.update(official_manual_url=details["manual_url"], manual_sha256=digest, manual_pages=pdf_pages(target))
            sidecar = directory / "manual.sha256.txt"
            sidecar.write_text(digest + "\n", encoding="utf-8")
            guide = (RESEARCH / "phase1" / details["guide_capture"]).read_text(encoding="utf-8")
            write_web(directory / "official-web.md", metadata["name"], details["product_url"], guide, details["scope"])
            if details.get("spec_capture"):
                spec = (RESEARCH / "phase1" / details["spec_capture"]).read_text(encoding="utf-8")
                (directory / "official-specs.md").write_text(
                    f"# {metadata['name']} 官方规格页\n\n- 来源: {details['product_url']}\n- 访问日期: {ACCESS_DATE}\n- 来源类型: `official_web`\n\n## 网页正文\n\n{spec.rstrip()}\n",
                    encoding="utf-8",
                )
            notes = f"# {metadata['brand']} {metadata['name']}\n\n- 状态: 已取得精确型号官方 PDF\n- 官方来源: {details['manual_url']}\n- 来源页面: {details['product_url']}\n- 访问日期: {ACCESS_DATE}\n- 页数: {metadata['manual_pages']}\n- SHA-256: {digest}\n- 型号边界: {details['scope']}\n"
        else:
            body = (RESEARCH / "phase1" / details["text_capture"]).read_text(encoding="utf-8")
            write_web(directory / "official-web.md", details["title"], details["product_url"], body, details["scope"])
            notes = f"# {metadata['brand']} {metadata['name']}\n\n- 状态: 已取得精确型号官方规格网页\n- 官方来源: {details['product_url']}\n- 访问日期: {ACCESS_DATE}\n- 来源类型: `official_web`\n- 型号边界: {details['scope']}\n"
        metadata_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        (directory / "notes.md").write_text(notes, encoding="utf-8")
        promoted.append(product_id)

    missing_path = KB / "missing.json"
    missing = json.loads(missing_path.read_text(encoding="utf-8"))
    missing = [record for record in missing if not (record.get("name") in {"MatePad Edge", "MatePad Pro 13.2 2025", "RG-EG105G V2"})]
    missing_path.write_text(json.dumps(missing, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    index_path = KB / "all-220-catalog-index.csv"
    rows = list(csv.DictReader(index_path.open(encoding="utf-8-sig", newline="")))
    for row in rows:
        if row["product_id"] in PRODUCTS:
            row["status"] = "PDF已下载" if "pdf_capture" in PRODUCTS[row["product_id"]] else "官方网页已整理"
            if "pdf_capture" in PRODUCTS[row["product_id"]]:
                metadata = json.loads(source_path(row["product_id"]).read_text(encoding="utf-8"))
                row["sha256"] = metadata["manual_sha256"]
                row["pages"] = str(metadata["manual_pages"])
                row["manual_url"] = metadata["official_manual_url"]
            row["note"] = "精确型号官方来源已核验；网页资料不是厂商PDF" if "pdf_capture" not in PRODUCTS[row["product_id"]] else "精确型号官方用户指南"
    with index_path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=rows[0].keys())
        writer.writeheader()
        writer.writerows(rows)

    manifest_path = KB / "official-web-import-draft.json"
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    records = {record["product_id"]: record for record in manifest.get("records", [])}
    for product_id, details in PRODUCTS.items():
        if "pdf_capture" not in details:
            web_path = KB / details["category_id"] / product_id / "official-web.md"
            records[product_id] = {
                "product_id": product_id, "category_id": details["category_id"], "status": "confirmed",
                "source_type": "official_web", "source_path": str(web_path.relative_to(ROOT)).replace("\\", "/"),
                "source_url": details["product_url"], "accessed_date": ACCESS_DATE,
                "sha256": sha256(web_path), "ingest_eligible": True,
            }
    manifest["research_date"] = ACCESS_DATE
    manifest["records"] = sorted(records.values(), key=lambda record: (record["category_id"], record["product_id"]))
    manifest_path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"promoted": promoted, "remaining_missing_records": len(missing), "web_manifest_records": len(records)}, ensure_ascii=False))


if __name__ == "__main__":
    main()
