#!/usr/bin/env python3
"""Shared Apify REST helpers for vault ingestion scripts."""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import copy
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REGISTRY_PATH = REPO_ROOT / "data/config/apify-actor-registry.json"
FAILURES_PATH = REPO_ROOT / "data/manifests/ingestion-failures.json"
ROUTING_PATH = REPO_ROOT / "data/manifests/ingestion-routing.json"
APIFY_RUNS_DIR = REPO_ROOT / "data/apify_runs"
APIFY_BASE = "https://api.apify.com/v2"


def load_token() -> str:
    token = os.environ.get("APIFY_TOKEN", "").strip()
    if not token:
        print("ERROR: APIFY_TOKEN not set. source .env first.", file=sys.stderr)
        sys.exit(1)
    return token


def apify_request(token: str, method: str, path: str, body: dict | None = None, timeout: int = 120) -> Any:
    url = f"{APIFY_BASE}{path}"
    data = None
    headers = {"Authorization": f"Bearer {token}"}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return json.loads(resp.read().decode())
    except urllib.error.HTTPError as e:
        err_body = e.read().decode()
        raise RuntimeError(f"HTTP {e.code} {method} {path}: {err_body[:500]}") from e


def actor_ref(actor_id: str) -> str:
    return actor_id.replace("/", "~")


def render_template(template: Any, variables: dict[str, str]) -> Any:
    if isinstance(template, str):
        out = template
        for k, v in variables.items():
            out = out.replace(f"{{{{{k}}}}}", v)
        return out
    if isinstance(template, list):
        return [render_template(x, variables) for x in template]
    if isinstance(template, dict):
        return {k: render_template(v, variables) for k, v in template.items()}
    return template


def start_actor_run(token: str, actor_id: str, actor_input: dict) -> dict:
    return apify_request(token, "POST", f"/acts/{actor_ref(actor_id)}/runs", actor_input)


def wait_for_run(token: str, run_id: str, poll_sec: int = 5, max_wait_sec: int = 7200) -> dict:
    started = time.time()
    while True:
        run = apify_request(token, "GET", f"/actor-runs/{run_id}")
        data = run.get("data", run)
        status = data.get("status")
        if status in {"SUCCEEDED", "FAILED", "ABORTED", "TIMED-OUT"}:
            return data
        if time.time() - started > max_wait_sec:
            raise TimeoutError(f"Run {run_id} timed out (status={status})")
        time.sleep(poll_sec)


def fetch_dataset_items(token: str, dataset_id: str) -> list[dict]:
    items: list[dict] = []
    offset = 0
    limit = 1000
    while True:
        payload = apify_request(token, "GET", f"/datasets/{dataset_id}/items?offset={offset}&limit={limit}")
        if isinstance(payload, list):
            batch = payload
        else:
            batch = payload.get("data", {}).get("items") or payload.get("items") or []
        if not batch:
            break
        items.extend(batch)
        if len(batch) < limit:
            break
        offset += limit
    return items


def load_registry() -> dict:
    return json.loads(REGISTRY_PATH.read_text())


def load_failures() -> dict:
    if FAILURES_PATH.exists():
        return json.loads(FAILURES_PATH.read_text())
    return {"items": [], "updated_at": None}


def save_failures(data: dict) -> None:
    data["updated_at"] = datetime.now(timezone.utc).isoformat()
    FAILURES_PATH.parent.mkdir(parents=True, exist_ok=True)
    FAILURES_PATH.write_text(json.dumps(data, indent=2))


def append_routing(entry: dict) -> None:
    ROUTING_PATH.parent.mkdir(parents=True, exist_ok=True)
    if ROUTING_PATH.exists():
        log = json.loads(ROUTING_PATH.read_text())
    else:
        log = {"entries": []}
    entry["logged_at"] = datetime.now(timezone.utc).isoformat()
    log["entries"].append(entry)
    ROUTING_PATH.write_text(json.dumps(log, indent=2))


def extract_text_from_item(item: dict, output_fields: list[str]) -> tuple[str, list[dict]]:
    """Normalize actor output to plain text + optional segments."""
    for field in output_fields:
        val = item.get(field)
        if isinstance(val, str) and val.strip():
            return val.strip(), []
        if isinstance(val, list) and val:
            if isinstance(val[0], dict) and (val[0].get("text") or val[0].get("caption")):
                segs = []
                for c in val:
                    text = (c.get("text") or c.get("caption") or "").strip()
                    if text:
                        segs.append({"start": c.get("start", 0), "text": text})
                return "\n".join(s["text"] for s in segs), segs
    # YouTube supreme_coder shape
    if "transcript" in item:
        if isinstance(item["transcript"], list):
            segs = []
            for c in item["transcript"]:
                text = (c.get("text") or "").strip()
                if text:
                    segs.append({"start": c.get("start", 0), "text": text})
            return "\n".join(s["text"] for s in segs), segs
        if isinstance(item["transcript"], str):
            return item["transcript"].strip(), []
    if item.get("markdown"):
        return str(item["markdown"]).strip(), []
    if item.get("text"):
        return str(item["text"]).strip(), []
    return "", []


def run_actor(
    token: str,
    actor_id: str,
    actor_input: dict,
    *,
    max_wait_sec: int = 7200,
    save_run: bool = True,
) -> tuple[dict, list[dict]]:
    run_resp = start_actor_run(token, actor_id, actor_input)
    run_data = run_resp.get("data", run_resp)
    run_id = run_data["id"]
    dataset_id = run_data.get("defaultDatasetId")

    if save_run:
        run_dir = APIFY_RUNS_DIR / run_id
        run_dir.mkdir(parents=True, exist_ok=True)
        (run_dir / "input.json").write_text(json.dumps({"actor": actor_id, "input": actor_input}, indent=2))

    final = wait_for_run(token, run_id, max_wait_sec=max_wait_sec)
    if save_run:
        (APIFY_RUNS_DIR / run_id / "run.json").write_text(json.dumps(final, indent=2))

    items: list[dict] = []
    if final.get("status") == "SUCCEEDED" and dataset_id:
        items = fetch_dataset_items(token, dataset_id)
        if save_run:
            (APIFY_RUNS_DIR / run_id / "items.json").write_text(json.dumps(items, indent=2))
    return final, items


def run_chain_for_task(
    token: str,
    task: str,
    source_url: str,
    *,
    extra_vars: dict[str, str] | None = None,
) -> tuple[str | None, str | None, str | None, list[dict]]:
    """Walk actor chain for task. Returns (text, actor_used, run_id, segments)."""
    registry = load_registry()
    chain = registry["chains"].get(task)
    if not chain:
        return None, None, None, []

    variables = {"source_url": source_url}
    if extra_vars:
        variables.update(extra_vars)

    actors = chain.get("actors", [])
    if chain.get("then_chain"):
        nested_task = chain["then_chain"]
        return run_chain_for_task(token, nested_task, source_url, extra_vars=extra_vars)

    for spec in actors:
        actor_id = spec["actor_id"]
        actor_input = render_template(copy.deepcopy(spec["input_template"]), variables)
        try:
            final, items = run_actor(token, actor_id, actor_input)
            run_id = final.get("id")
            append_routing({
                "task": task,
                "source_url": source_url,
                "actor": actor_id,
                "run_id": run_id,
                "status": final.get("status"),
            })
            if final.get("status") != "SUCCEEDED":
                continue
            for item in items:
                text, segs = extract_text_from_item(item, spec.get("output_fields", []))
                if text.strip():
                    return text, actor_id, run_id, segs
        except Exception as e:
            append_routing({
                "task": task,
                "source_url": source_url,
                "actor": actor_id,
                "status": "error",
                "error": str(e)[:300],
            })
    return None, None, None, []


def enqueue_failure(
    item_id: str,
    task: str,
    source_url: str,
    failure_reason: str,
    *,
    title: str | None = None,
    meta: dict | None = None,
) -> None:
    data = load_failures()
    existing = {i["id"]: i for i in data.get("items", [])}
    if item_id in existing and existing[item_id].get("resolved"):
        return
    entry = existing.get(item_id) or {
        "id": item_id,
        "task": task,
        "source_url": source_url,
        "failure_reason": failure_reason,
        "attempts": [],
        "resolved": False,
    }
    if title:
        entry["title"] = title
    if meta:
        entry["meta"] = meta
    existing[item_id] = entry
    data["items"] = list(existing.values())
    save_failures(data)


def mark_failure_attempt(item_id: str, actor: str, run_id: str | None, status: str, error: str | None = None) -> None:
    data = load_failures()
    for item in data.get("items", []):
        if item["id"] == item_id:
            item.setdefault("attempts", []).append({
                "actor": actor,
                "run_id": run_id,
                "status": status,
                "error": error,
                "at": datetime.now(timezone.utc).isoformat(),
            })
            break
    save_failures(data)


def resolve_failure(item_id: str, actor_used: str, ingestion_path: str = "fallback") -> None:
    data = load_failures()
    for item in data.get("items", []):
        if item["id"] == item_id:
            item["resolved"] = True
            item["resolved_at"] = datetime.now(timezone.utc).isoformat()
            item["actor_used"] = actor_used
            item["ingestion_path"] = ingestion_path
            break
    save_failures(data)


def video_id_from_url(url: str) -> str:
    m = re.search(r"(?:v=|youtu\.be/)([A-Za-z0-9_-]{11})", url)
    return m.group(1) if m else ""
