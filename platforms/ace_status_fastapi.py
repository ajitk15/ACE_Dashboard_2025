"""
FastAPI app to check IBM App Connect Enterprise (ACE) Node, Integration Server and Application status

How it works (summary):
- Accepts a JSON payload describing nodes, integration_servers and applications to probe.
- Probes each entry concurrently using async HTTP requests (httpx).
- Determines individual status from HTTP code + optional JSON `status` field sent by the target.
- Produces a consolidated JSON response. If any individual component is down, overall_health = "fail".

Install dependencies:
    pip install fastapi uvicorn httpx

Run:
    uvicorn ace_status_fastapi:app --reload --port 8000

Example POST body (to /status):
{
  "nodes": [
    {"name": "node-1", "base_url": "http://ace-node1:7800", "health_endpoint": "/monitoring/health", "auth": {"type": "basic", "username": "admin", "password": "secret"}}
  ],
  "integration_servers": [
    {"name": "integration-server-1", "base_url": "http://ace-is1:7800", "health_endpoint": "/monitoring/health"}
  ],
  "applications": [
    {"name": "app-1", "base_url": "http://ace-is1:7800", "health_endpoint": "/appstatus"}
  ],
  "timeout_seconds": 5
}

The app is purposely generic: if your ACE management endpoints are different, pass the right `health_endpoint` for each entry.
"""
from typing import List, Optional, Dict, Any
from datetime import datetime, timezone
import asyncio

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel, Field
import httpx
from fastapi.middleware.cors import CORSMiddleware

app = FastAPI(title="ACE Consolidated Status API")

# Allow CORS for testing (adjust origins in production)
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# --- Pydantic models for request/response ---
class BasicAuth(BaseModel):
    type: str = Field("basic", description="Currently only 'basic' supported")
    username: str
    password: str


class ComponentProbe(BaseModel):
    name: str
    base_url: str
    health_endpoint: Optional[str] = Field(None, description="Path to probe, e.g. /monitoring/health or /status")
    auth: Optional[BasicAuth] = None


class StatusRequest(BaseModel):
    nodes: Optional[List[ComponentProbe]] = []
    integration_servers: Optional[List[ComponentProbe]] = []
    applications: Optional[List[ComponentProbe]] = []
    timeout_seconds: Optional[float] = 5.0
    concurrency: Optional[int] = 20


class ProbeResult(BaseModel):
    name: str
    url: str
    status: str  # pass / fail
    http_status: Optional[int] = None
    details: Optional[Dict[str, Any]] = None


class ConsolidatedStatus(BaseModel):
    nodes: List[ProbeResult]
    integration_servers: List[ProbeResult]
    applications: List[ProbeResult]
    overall_health: str
    generated_at: str


# --- Helper functions ---
async def probe_one(client: httpx.AsyncClient, item: ComponentProbe, timeout: float) -> ProbeResult:
    """Probe a single component. Returns ProbeResult."""
    # Build URL
    endpoint = item.health_endpoint or "/monitoring/health"
    # If health_endpoint seems absolute, don't join
    if endpoint.startswith("http://") or endpoint.startswith("https://"):
        url = endpoint
    else:
        url = item.base_url.rstrip("/") + endpoint if endpoint.startswith("/") else item.base_url.rstrip("/") + "/" + endpoint

    headers = {"Accept": "application/json, text/plain, */*"}

    # Prepare auth
    auth = None
    if item.auth:
        if item.auth.type.lower() == "basic":
            auth = (item.auth.username, item.auth.password)

    result = ProbeResult(name=item.name, url=url, status="fail", http_status=None, details=None)

    try:
        resp = await client.get(url, timeout=timeout, auth=auth)
        result.http_status = resp.status_code

        # Consider any 2xx as success, but also inspect JSON 'status' if available
        if 200 <= resp.status_code < 300:
            is_up = True
            details = None
            # try parse json
            try:
                body = resp.json()
                details = body
                # heuristics: many services return {"status":"UP"} or {"State":"running"}
                status_candidates = []
                if isinstance(body, dict):
                    for key in ["status", "Status", "state", "State", "health"]:
                        if key in body:
                            status_candidates.append(str(body[key]).lower())
                # if any candidate equals up/running/ok/true/pass => up
                for c in status_candidates:
                    if any(k in c for k in ["up", "running", "ok", "pass", "true"]):
                        is_up = True
                        break
                    if any(k in c for k in ["down", "fail", "false", "stopped", "error"]):
                        is_up = False
                        break

            except Exception:
                # non-json body - still treat 2xx as up
                details = {"text": resp.text[:1000]}

            result.details = details
            result.status = "pass" if is_up else "fail"
        else:
            # non-2xx codes => fail
            try:
                result.details = resp.json()
            except Exception:
                result.details = {"text": resp.text[:1000]}
            result.status = "fail"

    except httpx.RequestError as e:
        result.details = {"error": str(e)}
        result.status = "fail"
    except Exception as e:
        result.details = {"error": str(e)}
        result.status = "fail"

    return result


async def probe_list(items: List[ComponentProbe], timeout: float, concurrency: int) -> List[ProbeResult]:
    results: List[ProbeResult] = []
    if not items:
        return results

    limit = asyncio.Semaphore(concurrency)

    async with httpx.AsyncClient(follow_redirects=True) as client:

        async def _limited_probe(item: ComponentProbe):
            async with limit:
                return await probe_one(client, item, timeout)

        tasks = [asyncio.create_task(_limited_probe(item)) for item in items]
        for t in asyncio.as_completed(tasks):
            try:
                r = await t
                results.append(r)
            except Exception as e:
                # Shouldn't usually happen since probe_one handles its exceptions
                results.append(ProbeResult(name="unknown", url="", status="fail", details={"error": str(e)}))

    return results


# --- API endpoints ---
@app.post("/status", response_model=ConsolidatedStatus)
async def get_consolidated_status(req: StatusRequest):
    # Run probes concurrently for all three categories
    timeout = req.timeout_seconds or 5.0
    concurrency = max(1, req.concurrency or 20)

    # Launch three probe_list coroutines concurrently
    nodes_task = asyncio.create_task(probe_list(req.nodes or [], timeout=timeout, concurrency=concurrency))
    is_task = asyncio.create_task(probe_list(req.integration_servers or [], timeout=timeout, concurrency=concurrency))
    apps_task = asyncio.create_task(probe_list(req.applications or [], timeout=timeout, concurrency=concurrency))

    nodes_res, is_res, apps_res = await asyncio.gather(nodes_task, is_task, apps_task)

    # Decide overall health: fail if any item's status == fail
    any_fail = any(r.status == "fail" for r in (nodes_res + is_res + apps_res))
    overall = "fail" if any_fail else "pass"

    resp = ConsolidatedStatus(
        nodes=nodes_res,
        integration_servers=is_res,
        applications=apps_res,
        overall_health=overall,
        generated_at=datetime.now(timezone.utc).isoformat(),
    )
    return resp


@app.get("/ping")
async def ping():
    return {"status": "pong", "time": datetime.now(timezone.utc).isoformat()}


# Optional health-check convenience endpoint: accepts comma-separated urls in query for quick checks
@app.get("/quick-check")
async def quick_check(urls: str, timeout_seconds: float = 5.0):
    """Quick check multiple urls provided as comma separated list. Returns simple pass/fail per url."""
    parts = [u.strip() for u in urls.split(",") if u.strip()]
    items = [ComponentProbe(name=f"quick-{i}", base_url=u, health_endpoint="") for i, u in enumerate(parts)]
    res = await probe_list(items, timeout=timeout_seconds, concurrency=10)
    overall = "fail" if any(r.status == "fail" for r in res) else "pass"
    return {"results": res, "overall_health": overall}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run("ace_status_fastapi:app", host="0.0.0.0", port=8000, reload=True)
