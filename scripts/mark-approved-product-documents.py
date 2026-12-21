"""Mark the reviewed demo product Markdown documents as approved for import."""

from __future__ import annotations

import argparse
import re
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SOURCE_ROOT = ROOT / "知识库" / "demo-generated"
STATUS = "资料状态：已人工确认，待导入"


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, default=SOURCE_ROOT)
    args = parser.parse_args()
    source_root = args.source_root.resolve()
    paths = sorted(source_root.glob("*/*/product.md"))
    if not paths:
        raise SystemExit(f"没有找到商品 Markdown: {source_root}")
    changed = 0
    for path in paths:
        text = path.read_text(encoding="utf-8")
        updated, count = re.subn(r"^(?:-\s*)?资料状态：[^\r\n]+$", lambda match: re.sub(r"资料状态：.*$", STATUS, match.group(0)), text, count=1, flags=re.MULTILINE)
        if count == 0:
            raise SystemExit(f"商品文档缺少资料状态字段: {path}")
        if updated != text:
            path.write_text(updated, encoding="utf-8", newline="\n")
            changed += 1
    print({"documents": len(paths), "changed": changed, "status": STATUS})


if __name__ == "__main__":
    main()
