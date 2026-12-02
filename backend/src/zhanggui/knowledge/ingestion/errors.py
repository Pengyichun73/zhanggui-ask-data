class IngestionError(Exception):
    def __init__(self, code: str) -> None:
        self.code = code
        super().__init__(code)


class LeaseLost(IngestionError):
    def __init__(self) -> None:
        super().__init__("LEASE_LOST")


class NeedsOCR(IngestionError):
    def __init__(self) -> None:
        super().__init__("PDF_NEEDS_OCR")
