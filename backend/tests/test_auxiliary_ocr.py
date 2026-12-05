import json
import sys

import httpx
import pytest
from pypdf import PageObject, PdfWriter
from pypdf.generic import NameObject, TextStringObject

from zhanggui.core.config import Settings
from zhanggui.knowledge.ingestion import ocr, parser, preflight
from zhanggui.knowledge.ingestion.chunking import chunk_pages
from zhanggui.knowledge.ingestion.errors import IngestionError, NeedsOCR


def _response(texts, scores):
    return {"errorCode": 0, "result": {"ocrResults": [{"prunedResult": {
        "rec_texts": texts, "rec_scores": scores,
        "rec_boxes": [[0, 0, 100, 20] for _ in texts],
    }}]}}


def _pdf(tmp_path, monkeypatch, texts):
    path = tmp_path / "manual.pdf"
    with PdfWriter() as writer:
        for text in texts:
            page = writer.add_blank_page(width=595, height=842)
            page[NameObject("/TestText")] = TextStringObject(text)
        writer.write(path)
    monkeypatch.setattr(PageObject, "extract_text", lambda page: str(page.get("/TestText", "")))
    monkeypatch.setattr(parser, "_has_images", lambda *args: True)
    return path


def _mock_http(monkeypatch, handler):
    client = httpx.Client
    monkeypatch.setattr(ocr.httpx, "Client", lambda **kwargs: client(
        transport=httpx.MockTransport(handler), **kwargs,
    ))


def test_low_score_lines_are_excluded_from_chunks(tmp_path, monkeypatch):
    path = _pdf(tmp_path, monkeypatch, ["显示器接口介绍"])
    _mock_http(monkeypatch, lambda request: httpx.Response(200, json=_response(
        ["显示器接口介绍", "使用 HDMI 连接", "错误的参数 999V"], [0.99, 0.95, 0.2],
    )))
    parsed = ocr.LocalOcrParser(Settings())(path)
    page = parsed["pages"][0]
    assert page["text"].startswith("显示器接口介绍")
    assert page["text"].count("显示器接口介绍") == 1
    assert "【OCR 辅助文字】\n使用 HDMI 连接" in page["text"]
    assert page["text_sources"] == ["pdf_text", "ocr"]
    assert page["ocr_quality"] == {"accepted_lines": 2, "discarded_lines": 1}
    chunks = chunk_pages(parsed, "a" * 64, "b" * 64, "手册", chars=200, overlap=20)
    assert all("999V" not in chunk["content"] for chunk in chunks)
    assert all(chunk["page_start"] == chunk["page_end"] == 1 for chunk in chunks)


def test_threshold_boundary_and_all_low_scores():
    engine = ocr.LocalOcrParser(Settings(knowledge_ocr_min_score=0.5))
    assert engine._text(_response(["保留", "丢弃"], [0.5, 0.49])) == "保留"
    assert engine._text(_response(["丢弃"], [0.49])) == ""
    assert engine._text(_response([], [])) == ""


@pytest.mark.parametrize("score", [float("nan"), float("inf"), -0.1, 1.1, True, "0.9"])
def test_invalid_score_rejects_auxiliary_response(score):
    with pytest.raises(IngestionError, match="OCR_RESPONSE_INVALID"):
        ocr.LocalOcrParser(Settings())._text(_response(["正文"], [score]))


def test_invalid_coordinates_reject_auxiliary_response():
    body = _response(["正文"], [0.99])
    body["result"]["ocrResults"][0]["prunedResult"]["rec_boxes"] = [[5, 0, 1, 20]]
    with pytest.raises(IngestionError, match="OCR_RESPONSE_INVALID"):
        ocr.LocalOcrParser(Settings())._text(body)


def test_merge_preserves_primary_and_deduplicates():
    primary = "型号 AC10\n使用 HDMI 连接"
    merged, sources = parser._merge_text(primary, "型号 ＡＣ１０\n使用HDMI连接\n补充内容\n补充内容")
    assert merged == primary + "\n\n【OCR 辅助文字】\n补充内容"
    assert sources == ["pdf_text", "ocr"]


def test_all_low_scores_preserve_text_layer(tmp_path, monkeypatch):
    path = _pdf(tmp_path, monkeypatch, ["原始参数 220V"])
    _mock_http(monkeypatch, lambda request: httpx.Response(200, json=_response(["错误 999V"], [0.1])))
    parsed = ocr.LocalOcrParser(Settings())(path)
    page = parsed["pages"][0]
    assert page["text"] == "原始参数 220V"
    assert page["text_sources"] == ["pdf_text"]
    assert page["ocr_status"] == "no_usable_text"
    assert page["ocr_quality"]["discarded_lines"] == 1


@pytest.mark.parametrize("failure", ["unavailable", "timeout", "malformed", "invalid_json"])
def test_service_failure_skips_remaining_requests_in_document(tmp_path, monkeypatch, failure):
    path = _pdf(tmp_path, monkeypatch, ["第一页原文", "第二页原文"])
    requests = []

    def handler(request):
        requests.append(request)
        if failure == "timeout":
            raise httpx.ReadTimeout("timed out", request=request)
        if failure == "malformed":
            return httpx.Response(200, json={"errorCode": 0, "result": {}})
        if failure == "invalid_json":
            return httpx.Response(200, content=b"not json")
        return httpx.Response(503)

    _mock_http(monkeypatch, handler)
    parsed = ocr.LocalOcrParser(Settings())(path)
    assert len(requests) == 1
    assert [page["text"] for page in parsed["pages"]] == ["第一页原文", "第二页原文"]
    assert all(page["ocr_status"] == "skipped" for page in parsed["pages"])
    assert all(page["ocr_error_code"].startswith("OCR_") for page in parsed["pages"])


@pytest.mark.parametrize("auxiliary", ["", "↑"])
def test_empty_document_does_not_publish_only_a_source_label(tmp_path, monkeypatch, auxiliary):
    path = _pdf(tmp_path, monkeypatch, [""])
    with pytest.raises(NeedsOCR):
        parser.parse_pdf(path, ocr_page=lambda *args: auxiliary)


def test_valid_ocr_can_supply_scanned_page(tmp_path, monkeypatch):
    path = _pdf(tmp_path, monkeypatch, [""])
    parsed = parser.parse_pdf(path, ocr_page=lambda *args: "连接 HDMI 接口")
    assert parsed["pages"][0]["text_sources"] == ["ocr"]
    assert "连接 HDMI 接口" in parsed["pages"][0]["text"]


def test_text_only_mode_retains_unreadable_page_and_page_numbers(tmp_path, monkeypatch):
    path = _pdf(tmp_path, monkeypatch, ["第一页原文", ""])
    pages = parser.parse_pdf(path)["pages"]
    assert [page["page_number"] for page in pages] == [1, 2]
    assert pages[1]["text"] == ""
    assert pages[1]["ocr_status"] == "not_requested"


def test_non_ocr_failure_is_not_swallowed(tmp_path, monkeypatch):
    path = _pdf(tmp_path, monkeypatch, ["原文"])

    def fail(*args):
        raise IngestionError("CACHE_INVALID")

    with pytest.raises(IngestionError, match="CACHE_INVALID"):
        parser.parse_pdf(path, ocr_page=fail)


def test_ocr_page_limit_preserves_remaining_text(tmp_path, monkeypatch):
    path = _pdf(tmp_path, monkeypatch, ["第一页原文", "第二页原文"])
    _mock_http(monkeypatch, lambda request: httpx.Response(200, json=_response(["补充"], [0.99])))
    pages = ocr.LocalOcrParser(Settings(knowledge_ocr_max_pages=1))(path)["pages"]
    assert pages[0]["ocr_status"] == "accepted"
    assert pages[1]["text"] == "第二页原文"
    assert pages[1]["ocr_error_code"] == "OCR_PAGE_LIMIT"


def test_preflight_marks_optional_ocr_without_inventing_final_counts(tmp_path, monkeypatch, capsys):
    _pdf(tmp_path, monkeypatch, ["原文"])
    monkeypatch.setattr(sys, "argv", ["preflight", "--source", str(tmp_path), "--allow-ocr", "--limit", "1"])
    preflight.main()
    entry = json.loads(capsys.readouterr().out)["files"][0]
    assert entry["status"] == "ready"
    assert entry["requires_ocr"] is False
    assert entry["optional_ocr"] is True
    assert entry["chunks"] is None
    assert entry["characters"] is None


def test_new_parser_version_is_separate_from_strict_ocr():
    engine = ocr.LocalOcrParser(Settings())
    assert engine.version.startswith("pypdf-local-ocr-v2:")
    assert parser.PARSER_VERSION == "pypdf-text-v4-auxiliary-ocr"
