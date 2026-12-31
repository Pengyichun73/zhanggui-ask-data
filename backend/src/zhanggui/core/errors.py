from dataclasses import dataclass, field


@dataclass(slots=True)
class PlatformError(Exception):
    code: str
    message: str
    status_code: int
    details: dict | None = field(default=None, compare=False)

    def __str__(self) -> str:
        return self.message

    def public_details(self) -> dict:
        # 内部错误也使用 details 保存诊断信息，只有公开契约允许的键可进响应。
        if not self.details or self.status_code not in (409, 422):
            return {}
        allowed = {
            "SESSION_BUSY": ("blocking_runs",),
            "CHECKOUT_CONFLICT": ("price_changes", "shortages", "latest_quote"),
            "ROUND_CHANGED": ("round_id",),
            "ITEM_UNAVAILABLE": ("sku_ids",),
            "DUPLICATE_SKU": ("fields",),
            "INVALID_INPUT": ("fields",),
            "ORDER_EXPIRED": ("current_order",),
            "VERSION_CONFLICT": ("current_order",),
            "INVALID_ORDER_STATE": ("current_order",),
        }
        result = {key: self.details[key] for key in allowed.get(self.code, ()) if key in self.details}
        operation = self.details.get("operation")
        if (self.status_code == 409 and isinstance(operation, dict)
                and isinstance(operation.get("action"), str) and isinstance(operation.get("replayed"), bool)):
            result["operation"] = {"action": operation["action"], "replayed": operation["replayed"]}
        return result
