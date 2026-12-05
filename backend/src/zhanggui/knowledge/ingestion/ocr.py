import asyncio
import base64
import hashlib
import io
import json
import math
import time
from threading import Event
from pathlib import Path
from urllib.parse import urlsplit

import httpx

from zhanggui.core.config import Settings
from zhanggui.knowledge.ingestion.errors import IngestionError
from zhanggui.knowledge.ingestion.parser import PARSER_VERSION, parse_pdf


MAX_INPUT_BYTES = 26_214_400
MAX_RESPONSE_BYTES = 4 * 1024 * 1024
MAX_RENDER_PIXELS = 16_000_000


class LocalOcrParser:
    def __init__(self, settings: Settings) -> None:
        address = urlsplit(settings.knowledge_ocr_base_url)
        if (address.scheme not in {"http", "https"}
                or address.hostname not in {"ocr", "localhost", "127.0.0.1", "::1", "host.docker.internal"}
                or address.username or address.password or address.query or address.fragment
                or address.path not in {"", "/"}):
            raise ValueError("OCR 地址必须是本机 HTTP(S) 服务根地址")
        self.url = settings.knowledge_ocr_base_url.rstrip("/") + "/ocr"
        self.timeout = settings.knowledge_ocr_timeout_seconds
        self.max_pages = settings.knowledge_ocr_max_pages
        self.min_score = settings.knowledge_ocr_min_score
        contract = {
            "protocol": "paddlex-single-page-pdf-v2-auxiliary", "text_parser": PARSER_VERSION,
            "model": settings.knowledge_ocr_model_version, "min_score": self.min_score,
            "max_pages": self.max_pages, "max_input_bytes": MAX_INPUT_BYTES,
            "max_response_bytes": MAX_RESPONSE_BYTES, "max_render_pixels": MAX_RENDER_PIXELS,
        }
        fingerprint = hashlib.sha256(json.dumps(contract, sort_keys=True).encode()).hexdigest()
        self.version = "pypdf-local-ocr-v2:" + fingerprint

    def __call__(self, path: Path) -> dict:
        return self._parse(path, Event())

    async def parse_async(self, path: Path) -> dict:
        stop = Event()
        try:
            return await asyncio.to_thread(self._parse, path, stop)
        except asyncio.CancelledError:
            stop.set()
            raise

    def _parse(self, path: Path, stop: Event) -> dict:
        from pypdf import PdfWriter

        processed = 0
        unavailable_code = None
        diagnostics = {}
        with httpx.Client(timeout=httpx.Timeout(self.timeout, connect=5), trust_env=False,
                          follow_redirects=False) as client:
            def recognize(page, page_number):
                nonlocal processed, unavailable_code
                if stop.is_set():
                    raise asyncio.CancelledError()
                if unavailable_code is not None:
                    raise IngestionError(unavailable_code)
                processed += 1
                if processed > self.max_pages:
                    raise IngestionError("OCR_PAGE_LIMIT")
                dimensions = (float(page.mediabox.width), float(page.mediabox.height))
                scale = float(page.get("/UserUnit", 1))
                if (any(not math.isfinite(value) or value <= 0 for value in (*dimensions, scale))
                        or dimensions[0] * dimensions[1] * scale ** 2 * 4 > MAX_RENDER_PIXELS):
                    raise IngestionError("OCR_PAGE_TOO_LARGE")
                with PdfWriter() as writer, io.BytesIO() as buffer:
                    writer.add_page(page)
                    writer.write(buffer)
                    if buffer.tell() > MAX_INPUT_BYTES:
                        raise IngestionError("OCR_PAGE_TOO_LARGE")
                    encoded = base64.b64encode(buffer.getvalue()).decode("ascii")
                payload = {
                    "file": encoded, "fileType": 0, "visualize": False,
                    "useDocOrientationClassify": False, "useDocUnwarping": False,
                    "useTextlineOrientation": False,
                }
                deadline = time.monotonic() + self.timeout
                try:
                    with client.stream("POST", self.url, json=payload) as response:
                        if response.status_code != 200:
                            raise IngestionError("OCR_UNAVAILABLE")
                        body = bytearray()
                        for block in response.iter_bytes(chunk_size=65536):
                            if stop.is_set():
                                raise asyncio.CancelledError()
                            if time.monotonic() > deadline:
                                raise IngestionError("OCR_TIMEOUT")
                            body.extend(block)
                            if len(body) > MAX_RESPONSE_BYTES:
                                raise IngestionError("OCR_RESPONSE_INVALID")
                    result = json.loads(body)
                    text = self._text(result)
                    data = result["result"]["ocrResults"][0]["prunedResult"]
                    diagnostics[page_number] = {
                        "accepted_lines": sum(bool(line.strip()) and score >= self.min_score
                                              for line, score in zip(data["rec_texts"], data["rec_scores"], strict=True)),
                        "discarded_lines": sum(bool(line.strip()) and score < self.min_score
                                               for line, score in zip(data["rec_texts"], data["rec_scores"], strict=True)),
                    }
                    return text
                except IngestionError as exc:
                    if exc.code in {"OCR_UNAVAILABLE", "OCR_TIMEOUT", "OCR_RESPONSE_INVALID"}:
                        unavailable_code = exc.code
                    raise
                except httpx.TimeoutException:
                    unavailable_code = "OCR_TIMEOUT"
                    raise IngestionError("OCR_TIMEOUT") from None
                except httpx.HTTPError:
                    unavailable_code = "OCR_UNAVAILABLE"
                    raise IngestionError("OCR_UNAVAILABLE") from None
                except (ValueError, TypeError, KeyError):
                    unavailable_code = "OCR_RESPONSE_INVALID"
                    raise IngestionError("OCR_RESPONSE_INVALID") from None
                finally:
                    encoded = ""
                    payload.clear()

            parsed = parse_pdf(path, ocr_page=recognize, parser_version=self.version)
            for page in parsed["pages"]:
                if page["page_number"] in diagnostics:
                    page["ocr_quality"] = diagnostics[page["page_number"]]
            return parsed

    def _text(self, response: dict) -> str:
        if (not isinstance(response, dict) or type(response.get("errorCode")) is not int
                or response["errorCode"] != 0 or not isinstance(response.get("result"), dict)):
            raise IngestionError("OCR_RESPONSE_INVALID")
        results = response["result"].get("ocrResults")
        if not isinstance(results, list) or len(results) != 1 or not isinstance(results[0], dict):
            raise IngestionError("OCR_RESPONSE_INVALID")
        data = results[0].get("prunedResult")
        if not isinstance(data, dict):
            raise IngestionError("OCR_RESPONSE_INVALID")
        texts, scores, boxes = (data.get(name) for name in ("rec_texts", "rec_scores", "rec_boxes"))
        if (not all(isinstance(value, list) for value in (texts, scores, boxes))
                or not len(texts) == len(scores) == len(boxes)):
            raise IngestionError("OCR_RESPONSE_INVALID")
        lines = []
        for text, score, box in zip(texts, scores, boxes, strict=True):
            if (not isinstance(text, str) or type(score) not in {int, float}
                    or not math.isfinite(score) or not 0 <= score <= 1
                    or not isinstance(box, list) or len(box) != 4
                    or any(type(value) not in {int, float} or not math.isfinite(value) for value in box)
                    or box[0] < 0 or box[1] < 0 or box[2] < box[0] or box[3] < box[1]):
                raise IngestionError("OCR_RESPONSE_INVALID")
            if text.strip() and score >= self.min_score:
                lines.append(text.strip())
        return "\n".join(lines)
