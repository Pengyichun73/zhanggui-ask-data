"""使用 Settings 路径离线校验客服资源：python -m zhanggui.service.flows.validate。"""

from __future__ import annotations

import sys
from pathlib import Path

from pydantic import ValidationError

from zhanggui.core.config import PROJECT_ROOT, load_settings
from zhanggui.core.errors import PlatformError
from zhanggui.service.actions import build_action_registry
from zhanggui.service.flows.loader import load_catalog

def _resource_path(value: str) -> Path:
    path = Path(value)
    return path if path.is_absolute() else PROJECT_ROOT / path


def main() -> int:
    try:
        settings = load_settings()
        catalog, result = load_catalog(
            _resource_path(settings.service_flows_dir),
            _resource_path(settings.service_domains_dir),
            build_action_registry(),
            raise_on_error=False,
        )
    except ValidationError as error:
        for detail in error.errors(include_url=False, include_input=False):
            location = ".".join(str(part) for part in detail["loc"])
            print(f"FLOW_INVALID [{location}] {detail['msg']}", file=sys.stderr)
        return 1
    except PlatformError as error:
        print(f"{error.code}: {error.message}", file=sys.stderr)
        return 1
    except OSError as error:
        print(f"FLOW_INVALID: 无法读取客服资源：{error}", file=sys.stderr)
        return 1
    if not result.ok:
        for issue in result.issues:
            print(f"{issue.code} [{issue.flow_id}.{issue.step_id}] {issue.message}", file=sys.stderr)
        return 1
    print(f"Flow 校验通过：{len(catalog.flows)} 个流程。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
