"""Provision metrics/dashboard. Run: uv run python monitoring/setup.py PROJECT_ID."""
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import quote

import requests

project = sys.argv[1]
token = subprocess.check_output(["gcloud", "auth", "print-access-token"], text=True).strip()
session = requests.Session()
session.headers["Authorization"] = f"Bearer {token}"


def api(method, url, body=None, allow_missing=False):
    response = session.request(method, url, json=body, timeout=60)
    if allow_missing and response.status_code == 404:
        return None
    if not response.ok:
        raise RuntimeError(f"{method} {url}: {response.status_code} {response.text}")
    return response.json() if response.content else {}


base_filter = 'resource.type="cloud_run_revision" resource.labels.service_name="live-translation"'
logbase = f"https://logging.googleapis.com/v2/projects/{project}/metrics"
for name, event, labels in [
    ("live_translator/session_starts", "session_started", ["mode"]),
    ("live_translator/app_errors", "app_error", ["error_type"]),
]:
    body = {"name": name, "description": "Live Translator structured application events",
            "filter": f'{base_filter} jsonPayload.event="{event}"',
            "metricDescriptor": {"metricKind": "DELTA", "valueType": "INT64", "unit": "1",
                "labels": [{"key": key, "valueType": "STRING"} for key in labels]},
            "labelExtractors": {key: f"EXTRACT(jsonPayload.{key})" for key in labels}}
    metric_url = f"{logbase}/{quote(name, safe='')}"
    existing = api("GET", metric_url, allow_missing=True)
    api("PUT" if existing else "POST", metric_url if existing else logbase, body)

metric = "custom.googleapis.com/live_translator/active_sessions"
metricbase = f"https://monitoring.googleapis.com/v3/projects/{project}/metricDescriptors"
if api("GET", f"{metricbase}/{metric}", allow_missing=True) is None:
    api("POST", metricbase, {"type": metric, "metricKind": "GAUGE", "valueType": "INT64", "unit": "1",
        "displayName": "Live Translator active browser sessions",
        "description": "Accepted browser WebSockets, including idle tabs; sampled every 30 seconds.",
        "labels": [{"key": "mode", "valueType": "STRING"}]})

active = 'last_over_time({"custom.googleapis.com/live_translator/active_sessions",monitored_resource="generic_task",namespace="live-translation"}[2m])'


def query(metric_name, aligner, groups=(), period="60s"):
    return {"timeSeriesFilter": {
        "filter": f'metric.type="logging.googleapis.com/user/live_translator/{metric_name}" resource.type="cloud_run_revision"',
        "aggregation": {"alignmentPeriod": period, "perSeriesAligner": aligner,
                        "crossSeriesReducer": "REDUCE_SUM", "groupByFields": list(groups)}}}


def chart(title, q, label):
    return {"title": title, "xyChart": {"dataSets": [{"timeSeriesQuery": q, "plotType": "LINE"}],
            "yAxis": {"label": label, "scale": "LINEAR"}}}


widgets = [
    {"title": "How to read this dashboard", "text": {"format": "MARKDOWN", "content":
        "**Sessions = accepted browser WebSocket connections**, including idle tabs. Reconnects count as new starts; Gemini session rotation does not. Tokyo + US are summed across all revisions.\n\n"
        "Active counts refresh every 30s; samples older than 2m are excluded. Allow ingestion delay. No data is not proof of zero. Log metrics begin at provisioning time. Errors count log events/retry attempts, not affected users.\n\n"
        "Structured errors include caught SDK failures (RESOURCE_EXHAUSTED / 429 vs other), including recoverable retries. The logs panel also includes platform errors and warnings."}},
    {"title": "Active browser sessions — both regions", "scorecard": {
        "timeSeriesQuery": {"prometheusQuery": f"sum({active})"},
        "sparkChartView": {"sparkChartType": "SPARK_LINE"}}},
    chart("Active sessions by region", {"prometheusQuery": f"sum by (location) ({active})"}, "Connections"),
    chart("Active sessions by mode", {"prometheusQuery": f"sum by (mode) ({active})"}, "Connections"),
    chart("Session starts per minute", query("session_starts", "ALIGN_SUM", ["metric.label.mode"]), "Starts / minute"),
    chart("Session starts per 24-hour bucket", query("session_starts", "ALIGN_SUM", period="86400s"), "Starts / 24h"),
    chart("RESOURCE_EXHAUSTED / other application errors per minute", query("app_errors", "ALIGN_SUM", ["metric.label.error_type"]), "Error events / minute"),
    chart("HTTP 5xx responses per minute", {"timeSeriesFilter": {
        "filter": 'metric.type="run.googleapis.com/request_count" resource.type="cloud_run_revision" resource.labels.service_name="live-translation" metric.labels.response_code_class="5xx"',
        "aggregation": {"alignmentPeriod": "60s", "perSeriesAligner": "ALIGN_SUM", "crossSeriesReducer": "REDUCE_SUM"}}}, "Responses / minute"),
    {"title": "Errors and warnings — details", "logsPanel": {
        "filter": base_filter + ' (severity>=WARNING OR jsonPayload.event="app_error")',
        "resourceNames": [f"projects/{project}"]}},
]
dashboard = {"displayName": "Live Translator — sessions & errors", "gridLayout": {"columns": "2", "widgets": widgets}}
Path(__file__).with_name("dashboard.json").write_text(json.dumps(dashboard, indent=2) + "\n")
dashbase = f"https://monitoring.googleapis.com/v1/projects/{project}/dashboards"
items = []
page = dashbase
while page:
    result = api("GET", page)
    items.extend(result.get("dashboards", []))
    page = dashbase + "?pageToken=" + result["nextPageToken"] if result.get("nextPageToken") else None
existing = next((d for d in items if d["displayName"] == dashboard["displayName"]), None)
if existing:
    dashboard.update(name=existing["name"], etag=existing["etag"])
    result = api("PATCH", "https://monitoring.googleapis.com/v1/" + existing["name"], dashboard)
else:
    result = api("POST", dashbase, dashboard)
print(f'https://console.cloud.google.com/monitoring/dashboards/builder/{result["name"].split("/")[-1]}?project={project}')
