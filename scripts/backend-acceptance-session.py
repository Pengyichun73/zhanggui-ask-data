import json
import os
from pathlib import Path
import stat
import tempfile


ACCEPTANCE_SESSION_DIRECTORY = Path("/tmp/zg-backend-acceptance")


def session_record(directory=ACCEPTANCE_SESSION_DIRECTORY):
    path = directory / "session.json"
    try:
        metadata = path.lstat()
        if not stat.S_ISREG(metadata.st_mode) or metadata.st_mode & 0o077 or metadata.st_uid != os.getuid():
            raise ValueError("unsafe_acceptance_session_file")
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def save_session_record(record, directory=ACCEPTANCE_SESSION_DIRECTORY):
    directory.mkdir(mode=0o700, parents=True, exist_ok=True)
    metadata = directory.lstat()
    if not stat.S_ISDIR(metadata.st_mode) or metadata.st_mode & 0o077 or metadata.st_uid != os.getuid():
        raise ValueError("unsafe_acceptance_session_directory")
    descriptor, temporary = tempfile.mkstemp(dir=directory, prefix="session-", suffix=".tmp")
    try:
        with os.fdopen(descriptor, "w", encoding="utf-8") as stream:
            json.dump(record, stream)
        os.replace(temporary, directory / "session.json")
    finally:
        Path(temporary).unlink(missing_ok=True)


def remove_session_record(directory=ACCEPTANCE_SESSION_DIRECTORY):
    (directory / "session.json").unlink(missing_ok=True)


async def establish_acceptance_session(client, inputs, directory=ACCEPTANCE_SESSION_DIRECTORY):
    from zhanggui.auth.middleware import COOKIE

    username, password = inputs.get("username"), inputs.get("password")
    saved = session_record(directory)
    if saved:
        if username and saved.get("username") != username:
            return {"authenticated": False, "reason": "saved_session_username_mismatch", "http_status": 409}
        client.headers["cookie"] = COOKIE + "=" + saved["token"]
        identity = await client.get("/api/v1/auth/me")
        if identity.status_code == 200:
            user = identity.json().get("user", {})
            if user.get("id") != saved.get("account_id") or user.get("username") != saved.get("username"):
                return {"authenticated": False, "reason": "saved_session_identity_mismatch", "http_status": 409}
            return {"authenticated": True, "source": "reused_application_session", "http_status": 200,
                    "username": user["username"]}
        client.headers.pop("cookie", None)
        client.cookies.clear()
        if identity.status_code != 401:
            return {"authenticated": False, "reason": "saved_session_verification_unavailable", "http_status": identity.status_code}
        remove_session_record(directory)
    if not username or not password:
        return {"authenticated": False, "reason": "initial_login_or_expired_session_credentials_required", "http_status": None}
    login = await client.post("/api/v1/auth/login", json={"username": username, "password": password})
    if login.status_code != 200:
        return {"authenticated": False, "reason": "application_login_failed", "http_status": login.status_code}
    token = login.cookies.get(COOKIE)
    if not token:
        return {"authenticated": False, "reason": "application_session_cookie_missing", "http_status": 200}
    client.headers["cookie"] = COOKIE + "=" + token
    identity = await client.get("/api/v1/auth/me")
    user = identity.json().get("user", {}) if identity.status_code == 200 else {}
    if user.get("username") != username or not user.get("id"):
        await client.post("/api/v1/auth/logout")
        client.headers.pop("cookie", None)
        return {"authenticated": False, "reason": "login_identity_not_verified", "http_status": identity.status_code}
    try:
        save_session_record({"username": username, "account_id": user["id"], "token": token}, directory)
    except Exception:
        await client.post("/api/v1/auth/logout")
        client.headers.pop("cookie", None)
        raise
    return {"authenticated": True, "source": "new_application_login", "http_status": 200, "username": username}
