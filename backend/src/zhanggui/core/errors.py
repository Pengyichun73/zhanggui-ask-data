from dataclasses import dataclass, field


@dataclass(slots=True)
class PlatformError(Exception):
    code: str
    message: str
    status_code: int
    details: dict | None = field(default=None, compare=False)

    def __str__(self) -> str:
        return self.message
