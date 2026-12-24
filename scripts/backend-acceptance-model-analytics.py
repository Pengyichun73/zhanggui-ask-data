import asyncio, json, time, uuid
import httpx
from sqlalchemy import text

async def accept_model_analytics():
    from zhanggui.auth.middleware import COOKIE
    from zhanggui.core.config import load_settings
    from zhanggui.core.database import create_analytics_engines
    settings = load_settings()
    engines = create_analytics_engines(settings)
    saved = session_record()
    headers = {"origin": settings.app_auth_origins.split(",")[0].strip(), "cookie": COOKIE+"="+saved["token"]}
    if settings.app_auth_require_gateway and settings.trusted_gateway_secret:
        headers.update({"x-zhanggui-gateway-key": settings.trusted_gateway_secret.get_secret_value(), "x-zhanggui-subject": "backend-acceptance-local"})
    report={"scope":"analytics_model_sql","status":"running","cases":[],"model_requests_attempted":1}
    try:
        async with engines["dw"].connect() as connection:
            expected=int(await connection.scalar(text("SELECT COUNT(*) FROM fact_order")))
        async with httpx.AsyncClient(base_url="http://127.0.0.1:8000", headers=headers, timeout=40, trust_env=False) as client:
            query="请统计全部历史订单数量"
            response=await client.post("/api/v1/sessions", json={"mode":"analytics"})
            response.raise_for_status(); sid=response.json()["session_id"]
            response=await client.post(f"/api/v1/sessions/{sid}/runs", json={"query":query,"mode":"analytics","idempotency_key":"model_"+uuid.uuid4().hex})
            response.raise_for_status(); rid=response.json()["run_id"]
            started=time.monotonic()
            while True:
                current=(await client.get(f"/api/v1/runs/{rid}")).json()
                if current["status"] in {"completed","failed","cancelled","interrupted","waiting_input"}: break
                if time.monotonic()-started>180: raise TimeoutError("model_analytics_timeout")
                await asyncio.sleep(1)
            text_result=json.dumps(current.get("result"), ensure_ascii=False)
            passed=current["status"]=="completed" and str(expected) in text_result
            report["cases"].append({"id":"analytics.model","status":"passed" if passed else "failed","run_id":rid,"task_status":current["status"],"error_code":(current.get("error") or {}).get("code"),"reference_count":expected,"result_excerpt":text_result[:1200],"duration_seconds":round(time.monotonic()-started,2)})
            report["human_review_required"]=passed
        report["status"]=report["cases"][0]["status"]
    except Exception as error:
        report.update(status="failed", error_type=type(error).__name__)
    finally:
        for engine in engines.values():
            await engine.dispose()
    print("MODEL_ANALYTICS_RESULT="+json.dumps(report, ensure_ascii=False, default=str))
