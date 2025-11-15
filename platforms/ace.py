from fastapi import FastAPI, Query
import requests
import urllib3
from typing import List, Dict, Any

urllib3.disable_warnings()  # for self-signed ACE certs

app = FastAPI(title="ACE Health Check API")


def extract_servers_summary(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    servers = payload.get("children", {}).get("servers", {}).get("children", []) or []
    result = []
    for s in servers:
        result.append({
            "isname": s.get("name"),
            "isuri": s.get("uri"),
            "isstatus": s.get("active", {}).get("state", "unknown"),
            "applications": [],
            "server_detail_fetched": False,
            "server_detail_error": None,
        })
    return result


def parse_applications(server_detail: Dict[str, Any]) -> List[Dict[str, str]]:
    apps = []
    apps_node = server_detail.get("children", {}).get("applications", {}).get("children", []) or []
    if isinstance(apps_node, list):
        for a in apps_node:
            name = a.get("name")
            state = a.get("active", {}).get("state", "unknown")
            if name:
                apps.append({"name": name, "state": state})
    return apps


def fetch_server_detail_and_apps(session: requests.Session, base_url: str, isuri: str):
    if not isuri:
        return None, "missing isuri"

    # Build server detail URL dynamically
    path = isuri.lstrip("/")  # e.g. "apiv2/servers/snaps"
    server_detail_url = f"{base_url}/{path}?depth=3"

    try:
        r = session.get(server_detail_url, verify=False, timeout=10)
        r.raise_for_status()
        server_detail = r.json()
    except Exception as e:
        return None, f"server_detail_fetch_error: {server_detail_url} {e}"

    try:
        apps = parse_applications(server_detail)
    except Exception as e:
        return None, f"applications_parse_error: {e}"

    return apps, None


@app.get("/ace/health")
def ace_health(
    host: str = Query(..., description="Hostname or IP of ACE"),
    port: int = Query(..., description="Port number of ACE REST admin listener")
):
    """
    Example:
    GET /ace/health?host=ajitk15&port=4415
    """

    base_url = f"https://{host}:{port}"
    ace_url = f"{base_url}/apiv2?depth=4"

    session = requests.Session()

    # Fetch root API
    try:
        resp = session.get(ace_url, verify=False, timeout=10)
        resp.raise_for_status()
        root = resp.json()
    except Exception as e:
        return {
            "overall_health": "fail",
            "integration_servers": [],
            "error": f"Unable to reach ACE API at {ace_url}: {e}"
        }

    # Extract servers
    servers = extract_servers_summary(root)

    # Fetch server detail + apps for each server
    for s in servers:
        apps, err = fetch_server_detail_and_apps(session, base_url, s.get("isuri"))
        if err:
            s["server_detail_error"] = err
            s["server_detail_fetched"] = False
            s["applications"] = []
        else:
            s["server_detail_error"] = None
            s["server_detail_fetched"] = True
            s["applications"] = apps or []

    # Compute overall health:
    # 1. All servers must be started
    is_all_servers_started = all(s.get("isstatus") == "started" for s in servers)

    # 2. All applications across all servers must be started
    apps_all_started = all(
        all(app.get("state") == "started" for app in s.get("applications", []))
        for s in servers
    )

    overall_health = "pass" if (is_all_servers_started and apps_all_started) else "fail"

    return {
        "overall_health": overall_health,
        "integration_servers": servers
    }
