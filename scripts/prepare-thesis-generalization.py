"""Build an isolated page-level corpus and validate source-backed generalization cases."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
from pathlib import Path
from typing import Any


ROOT = Path(__file__).resolve().parents[1]


def read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def normalize(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def extract_text(pdf_path: Path, text_path: Path) -> str:
    if text_path.is_file():
        return text_path.read_text(encoding="utf-8")
    executable = shutil.which("pdftotext")
    if not executable:
        raise FileNotFoundError("未找到 pdftotext，且对应文本快照不存在")
    result = subprocess.run(
        [executable, "-layout", str(pdf_path), "-"],
        check=True,
        capture_output=True,
    )
    text = result.stdout.decode("utf-8", errors="replace")
    text_path.parent.mkdir(parents=True, exist_ok=True)
    text_path.write_text(text, encoding="utf-8")
    return text


def build_chunks(dataset: dict[str, Any]) -> tuple[list[dict[str, Any]], dict[str, list[str]]]:
    chunks: list[dict[str, Any]] = []
    page_texts: dict[str, list[str]] = {}
    for document in dataset["source_documents"]:
        pdf_path = (ROOT / document["path"]).resolve()
        if not pdf_path.is_file():
            raise FileNotFoundError(f"资料不存在：{document['path']}")
        if sha256(pdf_path) != document["sha256"]:
            raise ValueError(f"资料哈希不匹配：{document['path']}")
        text_path = pdf_path.with_suffix(".txt")
        text = extract_text(pdf_path, text_path)
        pages = text.split("\f")
        page_texts[document["id"]] = pages
        for page_number, content in enumerate(pages, 1):
            if not content.strip():
                continue
            chunk_id = hashlib.sha256(
                f"{document['id']}:{page_number}:{content}".encode("utf-8")
            ).hexdigest()
            chunks.append({
                "chunk_id": chunk_id,
                "document_id": document["id"],
                "document_title": document["title"],
                "page_start": page_number,
                "page_end": page_number,
                "content": content.strip(),
            })
    return chunks, page_texts


def validate_cases(dataset: dict[str, Any], page_texts: dict[str, list[str]]) -> dict[str, Any]:
    errors: list[str] = []
    for case in dataset["cases"]:
        if case["document_id"] not in page_texts:
            errors.append(f"{case['id']}: unknown document")
            continue
        pages = page_texts[case["document_id"]]
        for index, evidence in enumerate(case.get("evidence", [])):
            start = evidence["page_start"]
            end = evidence["page_end"]
            if start < 1 or end > len(pages) or start > end:
                errors.append(f"{case['id']}.evidence[{index}]: page range invalid")
                continue
            page_text = normalize(" ".join(pages[start - 1:end]))
            if normalize(evidence["quote"]) not in page_text:
                errors.append(f"{case['id']}.evidence[{index}]: quote not found on cited page")
    if errors:
        raise ValueError("\n".join(errors))
    return {
        "cases": len(dataset["cases"]),
        "positive_evidence_cases": sum(bool(case.get("evidence")) for case in dataset["cases"]),
        "boundary_cases": sum(not bool(case.get("evidence")) for case in dataset["cases"]),
        "documents": len(dataset["source_documents"]),
        "source_backed_quotes": sum(len(case.get("evidence", [])) for case in dataset["cases"]),
        "validated": True,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=Path("evaluation/knowledge/generalization-v1.json"))
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--overwrite", action="store_true")
    args = parser.parse_args()
    dataset_path = (ROOT / args.dataset).resolve() if not args.dataset.is_absolute() else args.dataset.resolve()
    output = (ROOT / args.output).resolve() if not args.output.is_absolute() else args.output.resolve()
    if output.exists() and not args.overwrite:
        parser.error(f"输出已存在：{output}；如需覆盖请传入 --overwrite")
    if ROOT not in output.parents:
        parser.error("输出必须位于项目根目录内")
    dataset = read_json(dataset_path)
    chunks, pages = build_chunks(dataset)
    summary = validate_cases(dataset, pages)
    corpus = {
        "schema_version": "knowledge-generalization-corpus.v1",
        "dataset_path": dataset_path.relative_to(ROOT).as_posix(),
        "dataset_sha256": sha256(dataset_path),
        "source_documents": [
            {key: document[key] for key in ("id", "title", "vendor", "model", "path", "sha256", "source_type")}
            for document in dataset["source_documents"]
        ],
        "summary": summary,
        "chunks": chunks,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(corpus, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(output), **summary}, ensure_ascii=False))


if __name__ == "__main__":
    main()
