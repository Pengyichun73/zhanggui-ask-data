from __future__ import annotations

import json
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "deploy/thesis/draft/figure-data-v4"
DATA = ROOT / "deploy/thesis/draft/figure-data/metrics-v3.json"
CHROME = Path(r"C:/Program Files/Google/Chrome/Application/chrome.exe")
if not CHROME.exists():
    CHROME = Path(r"C:/Program Files (x86)/Google/Chrome/Application/chrome.exe")

COLORS = ["#486581", "#6B8E9B", "#7CA6A6", "#C28B5D", "#A55D68"]
FONT = "Microsoft YaHei,SimSun,sans-serif"

def esc(value: object) -> str:
    return (str(value).replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;"))

def chart(title: str, labels: list[str], values: list[float], filename: str, ylabel: str, *, percent=False) -> None:
    width, height = 1400, 820
    left, right, top, bottom = 120, 60, 110, 150
    plot_w, plot_h = width - left - right, height - top - bottom
    max_value = max(values) if values else 1
    upper = max(1.0, max_value * 1.18) if percent else max(0.1, max_value * 1.18)
    y_ticks = 5
    parts = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}">',
             '<rect width="100%" height="100%" fill="#FFFFFF"/>',
             f'<text x="{left}" y="58" font-family="{FONT}" font-size="34" font-weight="700" fill="#17324D">{esc(title)}</text>']
    for tick in range(y_ticks + 1):
        value = upper * tick / y_ticks
        y = top + plot_h - plot_h * tick / y_ticks
        parts.append(f'<line x1="{left}" y1="{y:.1f}" x2="{left + plot_w}" y2="{y:.1f}" stroke="#E6ECF1" stroke-width="1"/>')
        label = f'{value * 100:.0f}%' if percent else f'{value:.2f}'
        parts.append(f'<text x="{left - 18}" y="{y + 6:.1f}" text-anchor="end" font-family="{FONT}" font-size="20" fill="#667085">{label}</text>')
    bar_w = plot_w / max(len(labels), 1) * 0.52
    for index, (label, value) in enumerate(zip(labels, values)):
        cx = left + plot_w * (index + 0.5) / len(labels)
        bar_h = plot_h * value / upper
        y = top + plot_h - bar_h
        color = COLORS[index % len(COLORS)]
        parts.append(f'<rect x="{cx - bar_w / 2:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" rx="8" fill="{color}"/>')
        value_label = f'{value * 100:.1f}%' if percent else f'{value:.4f}'
        parts.append(f'<text x="{cx:.1f}" y="{y - 14:.1f}" text-anchor="middle" font-family="{FONT}" font-size="20" fill="#1F2933">{value_label}</text>')
        parts.append(f'<text x="{cx:.1f}" y="{top + plot_h + 42}" text-anchor="middle" font-family="{FONT}" font-size="20" fill="#344054">{esc(label)}</text>')
    parts += [f'<line x1="{left}" y1="{top + plot_h}" x2="{left + plot_w}" y2="{top + plot_h}" stroke="#17324D" stroke-width="2"/>',
              f'<line x1="{left}" y1="{top}" x2="{left}" y2="{top + plot_h}" stroke="#17324D" stroke-width="2"/>',
              f'<text x="35" y="{top + plot_h / 2}" transform="rotate(-90 35 {top + plot_h / 2})" text-anchor="middle" font-family="{FONT}" font-size="21" fill="#667085">{esc(ylabel)}</text>',
              "</svg>"]
    svg = "\n".join(parts)
    svg_path = OUT / filename
    svg_path.write_text(svg, encoding="utf-8")
    if CHROME.exists():
        png = svg_path.with_suffix(".png")
        subprocess.run([str(CHROME), "--headless", "--disable-gpu", "--hide-scrollbars", f"--screenshot={png}", "--window-size=1400,820", svg_path.as_uri()], check=False, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)

def main() -> None:
    OUT.mkdir(parents=True, exist_ok=True)
    metrics = json.loads(DATA.read_text(encoding="utf-8"))
    rq1_labels = metrics["rq1"]["strategies"]
    chart("RQ1 各策略 MRR 对比", rq1_labels, metrics["rq1"]["mrr"], "rq1-ranking-metrics.svg", "MRR")
    chart("RQ1 各策略 nDCG@5 对比", rq1_labels, metrics["rq1"]["ndcg"], "rq1-quality-metrics.svg", "nDCG@5")
    chart("RQ2 有效回答覆盖率", metrics["rq2"]["groups"], metrics["rq2"]["coverage"], "rq2-coverage.svg", "覆盖率", percent=True)
    chart("RQ2 证据支持率", metrics["rq2"]["groups"], metrics["rq2"]["evidence"], "rq2-evidence.svg", "支持率", percent=True)
    chart("RQ3 常规题 NDCG@5", metrics["rq3"]["algorithms"], metrics["rq3"]["ndcg"], "rq3-ndcg.svg", "NDCG@5")
    (OUT / "metrics-v4.json").write_text(json.dumps(metrics, ensure_ascii=False, indent=2), encoding="utf-8")
    print(OUT)

if __name__ == "__main__":
    main()
