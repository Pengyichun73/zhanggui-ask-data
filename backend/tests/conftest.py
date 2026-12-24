import os

import pytest

from zhanggui.core.config import Settings


@pytest.fixture(autouse=True)
def isolate_unit_test_settings(monkeypatch, request):
    if request.path.name == "test_service_mysql_integration.py" and os.getenv("RUN_SERVICE_MYSQL_INTEGRATION") == "1":
        return
    settings_names = {str(field.validation_alias or name).upper() for name, field in Settings.model_fields.items()}
    for name in list(os.environ):
        if name.upper() in settings_names:
            monkeypatch.delenv(name)
    monkeypatch.setattr("zhanggui.core.config.load_dotenv", lambda *arguments, **options: False)
