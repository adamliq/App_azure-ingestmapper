"""Minimal Splunk REST client for the test scripts (standard library only).

Configure with environment variables:
  AZINV_SPLUNK_URL   default https://127.0.0.1:8089
  AZINV_SPLUNK_USER  default admin
  AZINV_SPLUNK_PASS  required
  AZINV_VERIFY_TLS   set to 1 to verify the management certificate
"""
import base64
import time
import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request

APP = "App_Azure_Resource_Inventory"
URL = os.environ.get("AZINV_SPLUNK_URL", "https://127.0.0.1:8089")
_ctx = ssl.create_default_context()
if os.environ.get("AZINV_VERIFY_TLS") != "1":
    _ctx.check_hostname = False
    _ctx.verify_mode = ssl.CERT_NONE


def _auth(creds=None):
    user, pw = creds or (os.environ.get("AZINV_SPLUNK_USER", "admin"), os.environ["AZINV_SPLUNK_PASS"])
    return "Basic " + base64.b64encode(f"{user}:{pw}".encode()).decode()


def request(path, data=None, creds=None):
    body = urllib.parse.urlencode(data).encode() if data is not None else None
    req = urllib.request.Request(URL + path, data=body)
    req.add_header("Authorization", _auth(creds))
    with urllib.request.urlopen(req, context=_ctx) as resp:
        return json.loads(resp.read() or b"{}")


class SearchError(Exception):
    pass


def search(query, earliest=None, latest=None, app=APP, creds=None):
    q = query.strip()
    if not q.startswith("|") and not q.startswith("search"):
        q = "search " + q
    data = {"search": q, "output_mode": "json", "exec_mode": "blocking"}
    if earliest:
        data["earliest_time"] = earliest
    if latest:
        data["latest_time"] = latest
    try:
        sid = request(f"/servicesNS/nobody/{app}/search/jobs", data, creds)["sid"]
    except urllib.error.HTTPError as e:
        raise SearchError(e.read().decode()[:2000])
    job = request(f"/services/search/jobs/{sid}?output_mode=json", None, creds)["entry"][0]["content"]
    errors = [m for m in job.get("messages", []) if m.get("type") in ("FATAL", "ERROR")]
    if job.get("isFailed") or errors:
        raise SearchError(json.dumps(job.get("messages"))[:2000])
    res = request(f"/services/search/jobs/{sid}/results?output_mode=json&count=0", None, creds)
    return res.get("results", [])


def reload_app():
    for ep in ("admin/macros", "data/transforms/lookups", "storage/collections/config",
               "saved/searches", "data/ui/views", "data/ui/nav"):
        try:
            request(f"/servicesNS/nobody/{APP}/{ep}/_reload?output_mode=json", {"output_mode": "json"})
        except (urllib.error.HTTPError, ValueError):
            pass


def wait_kvstore(timeout=300):
    """Block until KV Store reports ready, so tests never pass vacuously."""
    deadline = time.time() + timeout
    while time.time() < deadline:
        try:
            st = request("/services/kvstore/status?output_mode=json")["entry"][0]["content"]["current"]["status"]
            if st == "ready":
                return
        except Exception:  # noqa: BLE001 - server still starting
            pass
        time.sleep(5)
    raise RuntimeError("KV Store did not become ready")
