import io
import secrets
import uuid

import httpx


async def accept_accounts(admin, *, client_factory=httpx.AsyncClient):
    from PIL import Image
    from zhanggui.auth.avatar_media import PRESETS
    from zhanggui.auth.middleware import COOKIE

    username = "accept_m1_" + uuid.uuid4().hex[:20]
    initial_password = secrets.token_urlsafe(24)
    changed_password = secrets.token_urlsafe(24)
    reset_password = secrets.token_urlsafe(24)
    report = {"module": "M1", "status": "running", "checks": [], "requests": [], "mutations": [],
              "scope": "real_http_demo_account_lifecycle", "original_accounts_targeted": False,
              "model_calls_executed": False}
    identifier = None
    creation_attempted = False
    avatar_present = False
    headers = {name: value for name, value in admin.headers.items() if name.lower() != "cookie"}
    demo = client_factory(base_url=str(admin.base_url), headers=headers, timeout=30, trust_env=False)

    def check(name, condition, **details):
        report["checks"].append({"id": "M1." + name, "status": "passed" if condition else "failed", **details})
        if not condition:
            raise AssertionError(name)

    async def request(client, name, method, path, expected=200, **kwargs):
        response = await client.request(method, path, **kwargs)
        error_code = None
        if response.status_code >= 400:
            try:
                error_code = response.json().get("error", {}).get("code")
            except ValueError:
                pass
        report["requests"].append({"case": name, "method": method, "path": path.split("?")[0],
                                   "http_status": response.status_code, "error_code": error_code})
        check(name, response.status_code == expected, http_status=response.status_code, expected_status=expected)
        return response

    async def login(password, name):
        demo.headers.pop("cookie", None)
        demo.cookies.clear()
        response = await request(demo, name, "POST", "/api/v1/auth/login",
                                 json={"username": username, "password": password})
        token = response.cookies.get(COOKIE)
        check(name + ".cookie_issued", bool(token))
        demo.headers["cookie"] = COOKIE + "=" + token
        return response.json()["user"]

    async def find_demo():
        for offset in range(0, 100001, 20):
            response = await admin.get("/api/v1/admin/accounts", params={"offset": offset})
            if response.status_code != 200:
                raise RuntimeError("demo_lookup_failed")
            page = response.json()
            matches = [item for item in page["items"] if item["username"] == username]
            if matches:
                if len(matches) != 1 or not matches[0]["display_name"].startswith("验收演示 M1"):
                    raise RuntimeError("demo_identity_ambiguous")
                return matches[0]
            if not page.get("more"):
                return None
        raise RuntimeError("demo_lookup_incomplete")

    try:
        identity = await request(admin, "admin_identity", "GET", "/api/v1/auth/me")
        actor = identity.json()["user"]
        if "accounts.manage" not in actor.get("permissions", []) or actor.get("must_change_password"):
            report["checks"].append({"id": "M1.admin_permission", "status": "blocked", "reason": "active_super_admin_required"})
            report["status"] = "blocked"
            return report
        await request(admin, "admin_list", "GET", "/api/v1/admin/accounts")
        await request(admin, "invalid_account", "POST", "/api/v1/admin/accounts", expected=422,
                      json={"username": username, "display_name": "验收演示 M1", "password": initial_password, "roles": ["not_a_role"]})
        creation_attempted = True
        response = await request(admin, "create_demo", "POST", "/api/v1/admin/accounts",
                                 json={"username": username, "display_name": "验收演示 M1", "password": initial_password,
                                       "roles": ["customer_user"]})
        created = response.json()
        identifier = created["id"]
        report["mutations"].append({"type": "app_account", "id": identifier, "username": username,
                                    "retention": "retained_inactive_demo", "active_after_cleanup": None})
        check("created_identity", created["username"] == username and created["roles"] == ["customer_user"] and created["must_change_password"])
        check("create_readback", (await find_demo())["id"] == identifier)
        await request(admin, "duplicate_username", "POST", "/api/v1/admin/accounts", expected=409,
                      json={"username": username, "display_name": "验收演示 M1", "password": initial_password, "roles": ["customer_user"]})
        first = await login(initial_password, "initial_login")
        check("initial_password_change_required", first["must_change_password"])
        await request(demo, "initial_access_restricted", "GET", "/api/v1/catalog/categories", expected=403)
        await request(demo, "initial_password_change", "POST", "/api/v1/auth/password",
                      json={"old_password": initial_password, "new_password": changed_password})
        await request(demo, "password_revokes_session", "GET", "/api/v1/auth/me", expected=401)
        current = await login(changed_password, "changed_password_login")
        check("password_requirement_cleared", not current["must_change_password"])
        await request(demo, "ordinary_account_admin_denied", "GET", "/api/v1/admin/accounts", expected=403)
        await request(demo, "ordinary_account_create_denied", "POST", "/api/v1/admin/accounts", expected=403,
                      json={"username": username, "display_name": "验收演示 M1 禁止创建", "password": initial_password,
                            "roles": ["customer_user"]})
        await request(demo, "ordinary_account_update_denied", "PATCH", "/api/v1/admin/accounts/" + identifier,
                      expected=403, json={"roles": ["auditor"]})
        presets = sorted(PRESETS)
        check("preset_options", len(presets) >= 2)
        preset = next(item for item in presets if item != current["avatar_preset"])
        response = await request(demo, "preset_switch", "PATCH", "/api/v1/auth/profile", json={"avatar_preset": preset})
        check("preset_saved", response.json()["user"]["avatar_preset"] == preset)
        response = await request(demo, "profile_name", "PATCH", "/api/v1/auth/profile", json={"display_name": "验收演示 M1 已编辑"})
        profile = response.json()["user"]
        check("name_preserves_preset", profile["display_name"] == "验收演示 M1 已编辑" and profile["avatar_preset"] == preset)
        await request(demo, "empty_profile", "PATCH", "/api/v1/auth/profile", expected=422, json={})
        await request(demo, "invalid_preset", "PATCH", "/api/v1/auth/profile", expected=422, json={"avatar_preset": "not_a_preset"})
        avatar_present = True
        await request(demo, "avatar_type_spoof", "POST", "/api/v1/auth/avatar", expected=422,
                      files={"file": ("invalid.png", b"not an image", "image/png")})
        await request(demo, "avatar_file_limit", "POST", "/api/v1/auth/avatar", expected=413,
                      files={"file": ("large.png", b"x" * (2 * 1024 * 1024 + 1), "image/png")})
        image = io.BytesIO()
        Image.new("RGB", (48, 48), color=(30, 100, 180)).save(image, format="PNG")
        response = await request(demo, "avatar_upload", "POST", "/api/v1/auth/avatar",
                                 files={"file": ("acceptance.png", image.getvalue(), "image/png")})
        avatar_present = True
        avatar_url = response.json()["user"]["avatar_url"]
        check("avatar_url", isinstance(avatar_url, str) and avatar_url.startswith("/api/v1/auth/avatars/" + identifier + "?"))
        response = await request(demo, "avatar_read", "GET", avatar_url)
        with Image.open(io.BytesIO(response.content)) as stored:
            check("avatar_content", stored.format == "WEBP" and stored.size == (48, 48))
        check("avatar_delivery_headers", response.headers.get("content-type") == "image/webp" and
              response.headers.get("x-content-type-options") == "nosniff" and "private" in response.headers.get("cache-control", ""))
        await request(admin, "avatar_other_owner_denied", "GET", avatar_url, expected=404)
        response = await request(demo, "rename_uploaded_avatar", "PATCH", "/api/v1/auth/profile",
                                 json={"display_name": "验收演示 M1 头像保留"})
        renamed_url = response.json()["user"]["avatar_url"]
        check("name_preserves_upload", bool(renamed_url))
        response = await request(demo, "renamed_avatar_read", "GET", renamed_url)
        with Image.open(io.BytesIO(response.content)) as stored:
            check("renamed_avatar_content", stored.format == "WEBP" and stored.size == (48, 48))
        await request(demo, "avatar_restore", "DELETE", "/api/v1/auth/avatar")
        avatar_present = False
        response = await request(demo, "restored_profile", "GET", "/api/v1/auth/me")
        check("restored_preset", response.json()["user"]["avatar_url"] is None and response.json()["user"]["avatar_preset"] == preset)
        await request(demo, "removed_avatar_missing", "GET", renamed_url, expected=404)
        await request(admin, "version_conflict", "PATCH", "/api/v1/admin/accounts/" + identifier,
                      expected=409, json={"roles": ["auditor"], "expected_version": created["version"] + 1})
        await request(admin, "admin_edit_role", "PATCH", "/api/v1/admin/accounts/" + identifier,
                      json={"roles": ["auditor"], "expected_version": created["version"]})
        await request(demo, "role_edit_revokes_session", "GET", "/api/v1/auth/me", expected=401)
        updated = await login(changed_password, "updated_role_login")
        check("role_permissions_changed", updated["roles"] == ["auditor"] and "audit.read" in updated["permissions"])
        await request(demo, "auditor_cannot_manage_accounts", "GET", "/api/v1/admin/accounts", expected=403)
        await request(admin, "admin_reset_demo_password", "PATCH", "/api/v1/admin/accounts/" + identifier, json={"password": reset_password})
        await request(demo, "reset_revokes_session", "GET", "/api/v1/auth/me", expected=401)
        reset = await login(reset_password, "reset_password_login")
        check("reset_requires_change", reset["must_change_password"])
        await request(demo, "reset_password_change", "POST", "/api/v1/auth/password",
                      json={"old_password": reset_password, "new_password": changed_password})
        await login(changed_password, "final_demo_login")
        await request(admin, "admin_disable_demo", "PATCH", "/api/v1/admin/accounts/" + identifier, json={"active": False})
        await request(demo, "disabled_session_denied", "GET", "/api/v1/auth/me", expected=401)
        demo.headers.pop("cookie", None)
        demo.cookies.clear()
        await request(demo, "disabled_login_denied", "POST", "/api/v1/auth/login", expected=401,
                      json={"username": username, "password": changed_password})
    except Exception as error:
        report["status"] = "failed"
        report["error_type"] = type(error).__name__
        report["checks"].append({"id": "M1.execution", "status": "failed", "error_type": type(error).__name__})
    finally:
        if creation_attempted:
            try:
                retained = await find_demo()
                if retained is not None:
                    if identifier is None:
                        identifier = retained["id"]
                        report["mutations"].append({"type": "app_account", "id": identifier, "username": username,
                                                    "retention": "retained_inactive_demo", "active_after_cleanup": None})
                    check("cleanup_identity", retained["id"] == identifier and retained["id"] != actor["id"])
                    if avatar_present:
                        try:
                            await request(demo, "cleanup_avatar", "DELETE", "/api/v1/auth/avatar")
                        except Exception as error:
                            report["checks"].append({"id": "M1.cleanup_avatar", "status": "failed", "error_type": type(error).__name__})
                            report["status"] = "failed"
                    try:
                        await request(demo, "cleanup_logout", "POST", "/api/v1/auth/logout")
                    except Exception as error:
                        report["checks"].append({"id": "M1.cleanup_logout", "status": "failed", "error_type": type(error).__name__})
                        report["status"] = "failed"
                    await request(admin, "cleanup_disable_demo", "PATCH", "/api/v1/admin/accounts/" + identifier, json={"active": False})
                    retained = await find_demo()
                    check("cleanup_inactive_readback", retained is not None and retained["active"] is False)
                    report["mutations"][0]["active_after_cleanup"] = retained["active"]
                    report["mutations"][0]["avatar_cleanup_required"] = bool(retained.get("avatar_url"))
                else:
                    check("cleanup_no_untracked_account", identifier is None)
            except Exception as error:
                report["checks"].append({"id": "M1.cleanup", "status": "failed", "error_type": type(error).__name__})
                report["status"] = "failed"
        await demo.aclose()
    if report["status"] == "running":
        report["status"] = "passed"
    return report
