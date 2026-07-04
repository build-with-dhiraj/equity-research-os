#!/usr/bin/env python3
"""Warm-query service for the Munger/Buffett vault brain (ADDITIVE fast path).

WHY THIS EXISTS
---------------
Every CLI invocation of 29_vault_chat.py / 32_consult_brain.py pays a fixed cold
tax that the actual retrieval compute (~33 ms) is dwarfed by:

    process spawn           ~15 ms
    fastembed model load   ~261 ms   (import + TextEmbedding + first embed)
    lancedb connect          ~0 ms
    ScopedLanceDBBackend    ~1300 ms  (also loads fastembed AGAIN + scans 5000
                                       rows to build entity-specificity IDF)

So a scoped consult that issues 0 Azure calls STILL costs ~1.2 s cold, almost
all of it boot, not query. This server pays that tax ONCE at startup and then
holds the warm singletons (fastembed embedder, lancedb table, the heavy
ScopedLanceDBBackend with its precomputed entity-specificity, and the citation/
synthesis helpers). Repeated queries then run from the warm process.

WHAT IT REUSES (imports, does NOT reimplement)
----------------------------------------------
  * 31_vault_scoped.ScopedLanceDBBackend  — the actual hybrid+scope retrieval.
    One warm instance; per request we set .cached_scopes so the scope is
    caller-supplied (0 Azure), exactly like 32_consult_brain's scoped route.
  * 32_consult_brain                       — build_questions, STEP_FILTERS,
    STEP_ALIASES, MODELS, RRF_C, _allowed_for, _layer_weight, _build_principle.
    The consult endpoint runs the SAME question-formulation, corpus-scoped
    RRF-merge, hygiene-filter and principle-extraction as the CLI; only the
    backend is the warm singleton. The module-level _ALLOWED (binding scope, used
    by the /answer atomic-floor blend) is IMPORTED from 32 — single source of
    truth, no duplicate-regex drift.
  * 30_vault_reranker.RerankLanceDBBackend — lazily, only for a generic
    (model=general, no entities) consult, matching the CLI's generic route.
  * 29_vault_chat                          — build_source, synthesize, and the
    note-resolution helpers for the free-form cited answer. Retrieval reuses the
    warm scoped backend instead of building a fresh LanceDBBackend per call.

It does NOT change the default behavior of 29/32 — those modules are imported
read-only and their CLIs are untouched. This is a separate, opt-in surface.

ENDPOINTS (tiny stdlib http.server on 127.0.0.1, no extra deps)
---------------------------------------------------------------
  GET  /health
        -> {"ok": true, "warm": {...}}
  POST /consult   {company, model, step, entities?, k?}
        -> the SAME shape as 32_consult_brain.consult_brain(), served warm.
  POST /answer    {question, k?, mentor?, scoped?}
        -> {question, answer, sources:[...], azure_calls, retrieve_ms,
            generate_ms} — free-form cited buy/hold answer (29_vault_chat path).

CLI
---
  Start:   33_brain_server.py serve [--host 127.0.0.1] [--port 8077]
  Self-test (boots in-process, runs a real consult + a real cited answer, prints
  warm timings, then exits — used by the benchmark):
           33_brain_server.py selftest [--answer]

A thin client is also exposed for scripts:
           from importlib ... ; BrainClient(port).consult(...) / .answer(...)

Read-only on the vault and index. Nothing here mutates a note.
"""
from __future__ import annotations

import sys
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))
from repo import (  # noqa: E402
    REPO_ROOT, STATE_DIR, CONFIG_DIR, MANIFESTS_DIR, BRIDGE,
    SCRIPTS_DIR, VAULT_DIR, DOSSIER_DIR, EXTRACTED_DIR, PORTFOLIO_DIR,
)

import argparse
import importlib.util
import json
import re
import sys
import time
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(SCRIPT_DIR))

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8077

# Persistent scope-classify cache. Shared (same path + {question: scope} format)
# with eval_scoped_run.py so a question classified by either side is reused by
# the other. The warm /answer path loads this at boot and saves any newly
# classified scope, so repeat/similar questions cost 0 Azure on the classify.
SCOPE_CACHE_PATH = Path("/tmp/scope_classify_cache.json")


def _load_scope_cache() -> dict:
    if SCOPE_CACHE_PATH.exists():
        try:
            obj = json.loads(SCOPE_CACHE_PATH.read_text())
            return obj if isinstance(obj, dict) else {}
        except Exception:  # noqa: BLE001
            return {}
    return {}


def _save_scope_cache(cache: dict) -> None:
    try:
        SCOPE_CACHE_PATH.write_text(json.dumps(cache))
    except Exception:  # noqa: BLE001
        pass


# Principle-bearing (binding) notes only. IMPORTED from 32_consult_brain rather
# than re-compiled here, so the binding-scope regex has a SINGLE source of truth
# and the two files can never drift (Phase 0). Used by the atomic-floor blend to
# partition the pool into mentor atomics/raws (+ _synthesis) vs. dossier/position/
# MOC grounding — this is the binding scope (the /answer blend is not corpus-aware
# and must stay binding-only). Still byte-for-byte the same matcher 29_vault_chat
# and 32_consult_brain use.
def _load_consult_brain_module():
    path = SCRIPT_DIR / "32_consult_brain.py"
    spec = importlib.util.spec_from_file_location("consult_brain", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


_ALLOWED = _load_consult_brain_module()._ALLOWED


def _blend_atomic_floor(paths: list[str], k: int,
                        atomic_floor: int | None) -> list[str]:
    """Deterministic post-retrieval blend (0 Azure). Given a wider hybrid-ordered
    pool, return exactly k paths that guarantee a floor of mentor atomics sits
    ABOVE the dossier/position/MOC grounding, without evicting grounding when the
    pool is large enough to carry both.

    - Partition (preserving hybrid order): `atomics` = paths matching _ALLOWED
      (mentor atomic/raw + _synthesis); `grounding` = everything else.
    - floor = atomic_floor if given else k//2, clamped to >=1.
    - Reserve `floor` top atomics, fill the rest with top grounding; BACKFILL from
      the other bucket if either is thin, so we never return < k when the pool
      has >= k. Atomics are emitted FIRST so the sharpest principles lead context.
    - atomic_floor=0 short-circuits to the exact pre-blend behavior (top-k of the
      hybrid order) — the escape hatch.

    Logically identical to 29_vault_chat._blend_atomic_floor (the CLI twin).
    """
    if atomic_floor == 0:
        return paths[:k]
    floor = atomic_floor if atomic_floor is not None else k // 2
    floor = max(1, floor)
    atomics = [p for p in paths if _ALLOWED.match(p)]
    grounding = [p for p in paths if not _ALLOWED.match(p)]
    n_atomic = min(floor, len(atomics), k)
    chosen_atomic = atomics[:n_atomic]
    remaining = k - len(chosen_atomic)
    chosen_grounding = grounding[:remaining]
    # Backfill: if grounding was thin, pull more atomics; if still short, pull
    # more grounding. Never exceed k; never return < k when the pool has >= k.
    if len(chosen_grounding) < remaining:
        extra = atomics[n_atomic:n_atomic + (remaining - len(chosen_grounding))]
        chosen_atomic = chosen_atomic + extra
    deficit = k - (len(chosen_atomic) + len(chosen_grounding))
    if deficit > 0:
        used = set(chosen_atomic) | set(chosen_grounding)
        chosen_grounding = chosen_grounding + [
            p for p in grounding[remaining:] if p not in used][:deficit]
    return (chosen_atomic + chosen_grounding)[:k]


# ---------------------------------------------------------------------------
# Lazy load of the digit-prefixed pipeline modules (can't be plain imports)
# ---------------------------------------------------------------------------

def _load(modname: str, filename: str):
    path = SCRIPT_DIR / filename
    spec = importlib.util.spec_from_file_location(modname, path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


# ---------------------------------------------------------------------------
# The warm brain — built ONCE, reused for every request
# ---------------------------------------------------------------------------

class WarmBrain:
    """Holds the expensive singletons. Construction pays the full cold tax;
    every method after that is warm."""

    def __init__(self) -> None:
        t0 = time.perf_counter()
        self.vc = _load("vault_chat", "29_vault_chat.py")
        self.sc = _load("vault_scoped", "31_vault_scoped.py")
        self.cb = _load("consult_brain", "32_consult_brain.py")
        t_import = time.perf_counter()

        # The single heavy object: loads fastembed (261ms) + connects lancedb +
        # scans 5000 rows for entity-specificity (~1s). Reused for BOTH the
        # scoped consult and the free-form scoped/hybrid retrieval.
        self.scoped = self.sc.ScopedLanceDBBackend(rerank=False)
        t_scoped = time.perf_counter()

        # Reuse the embedder + table the scoped backend already loaded, so the
        # free-form answer path's score lookup doesn't load fastembed a 2nd time.
        self._embedder = self.scoped._embedder
        self._tbl = self.scoped._tbl

        self._reranker = None  # lazy; only a generic consult needs it
        # Persistent scope-classify cache (loaded once at boot; saved on new
        # classify). Keeps repeat/similar scoped questions 0-Azure on classify.
        self._scope_cache = _load_scope_cache()
        self.boot_ms = {
            "import_modules": round((t_import - t0) * 1000, 1),
            "build_scoped_backend": round((t_scoped - t_import) * 1000, 1),
            "total_boot": round((t_scoped - t0) * 1000, 1),
        }

    # -- reranker (lazy) ----------------------------------------------------
    def reranker(self):
        if self._reranker is None:
            vr = _load("vault_reranker", "30_vault_reranker.py")
            self._reranker = vr.RerankLanceDBBackend()
        return self._reranker

    # -- scoped consult (warm twin of 32_consult_brain.consult_brain) -------
    def consult(self, company: str, model: str, step: str,
                entities: list[str] | None = None, k: int = 8,
                corpus: str = "binding") -> dict:
        cb = self.cb
        allowed = cb._allowed_for(corpus)   # validates corpus; raises on unknown
        step = cb.STEP_ALIASES.get(step, step)
        if step not in cb.STEP_FILTERS:
            raise ValueError(
                f"unknown step {step!r}; choose from {sorted(cb.STEP_FILTERS)}")
        if model not in cb.MODELS:
            raise ValueError(f"unknown model {model!r}; choose from {cb.MODELS}")
        entities = [e for e in (entities or []) if e]
        filters = cb.STEP_FILTERS[step]
        questions = cb.build_questions(company, model, step)
        fetch_n = max(2 * k + 10, 20)

        scoped_route = (model != "general") or bool(entities)
        azure_calls = 0
        degraded = False
        per_q_paths: list[list[str]] = []
        t_ret = time.perf_counter()

        if scoped_route:
            # Reuse the WARM scoped backend; supply the scope so the Azure
            # classifier is bypassed (0 Azure), identical to the CLI's route.
            scope = {"model": model if model != "general" else None,
                     "filters": filters, "entities": entities, "scoped": True}
            backend = self.scoped
            backend.cached_scopes = {q: scope for q in questions}
            route = "scoped"
            for q in questions:
                try:
                    per_q_paths.append(backend.topk(q, fetch_n))
                except Exception as exc:  # noqa: BLE001
                    print(f"[warm consult] scoped retrieval failed for {q!r}: "
                          f"{exc}", file=sys.stderr)
                    per_q_paths.append([])
                    degraded = True
        else:
            # Generic conceptual -> hybrid + GPT rerank (1 Azure call/question).
            route = "generic-rerank"
            backend = self.reranker()
            for q in questions:
                try:
                    per_q_paths.append(backend.topk(q, fetch_n))
                    azure_calls += 1
                except Exception as exc:  # noqa: BLE001
                    print(f"[warm consult] rerank failed for {q!r}: {exc}",
                          file=sys.stderr)
                    degraded = True
                    per_q_paths.append(
                        self.scoped._be.topk(q, fetch_n))  # warm plain hybrid
        retrieve_ms = round((time.perf_counter() - t_ret) * 1000, 1)

        # RRF-merge + hygiene filter (scoped to `corpus`) + per-layer down-weight
        # + principle extraction — reuse the CLI's constants, _allowed_for,
        # _layer_weight and _build_principle so the warm path is byte-identical to
        # the CLI. For corpus=binding (the default) `allowed` is the original
        # binding regex and every weight is 1.0 -> identical to the pre-corpus loop.
        rrf: dict[str, float] = {}
        hit_qs: dict[str, set] = {}
        for qi, paths in enumerate(per_q_paths):
            for rank, p in enumerate(paths):
                if not allowed.match(p):
                    continue
                rrf[p] = rrf.get(p, 0.0) + cb._layer_weight(p) / (cb.RRF_C + rank)
                hit_qs.setdefault(p, set()).add(qi)
        ordered = sorted(rrf, key=lambda p: (-rrf[p], p))

        principles: list[dict] = []
        for p in ordered:
            pr = cb._build_principle(p, self.vc)
            if pr is None:
                continue
            pr["rrf_score"] = round(rrf[p], 5)
            pr["retrieved_by"] = sorted(hit_qs[p])
            principles.append(pr)
            if len(principles) >= k:
                break

        return {
            "company": company, "model": model, "step": step,
            "filters": filters, "entities": entities, "corpus": corpus,
            "route": route, "questions": questions, "azure_calls": azure_calls,
            "degraded": degraded, "retrieve_ms": retrieve_ms,
            "principles": principles,
        }

    # -- warm retrieval for the free-form cited answer ----------------------
    def _retrieve_warm(self, question: str, k: int, mentor: str | None,
                       scoped: bool, atomic_floor: int | None = None) -> list[dict]:
        """Warm twin of 29_vault_chat.retrieve: same ordering + same atomic-floor
        blend, but reuse the warm scoped backend + warm embedder/table instead of
        rebuilding them."""
        vc = self.vc
        # Over-fetch a wider pool: k*6 when filtering by mentor; max(k, 30)
        # otherwise so the atomic-floor blend has a real atomics-vs-grounding pool.
        fetch_k = k * 6 if mentor else max(k, 30)
        if scoped:
            # Reuse a persisted scope if we have one (0 Azure); otherwise classify
            # ONCE here, persist it (memory + disk), and hand it to the backend so
            # topk doesn't re-classify. Repeat/similar questions are then 0-Azure.
            scope = self._scope_cache.get(question)
            if scope is None:
                scope = self.sc.classify_scope(question)  # 1 Azure call
                self._scope_cache[question] = scope
                _save_scope_cache(self._scope_cache)
            self.scoped.cached_scopes = {question: scope}
            paths = self.scoped.topk(question, fetch_k)
        else:
            # Pure hybrid via the warm backend's underlying LanceDBBackend (the
            # exact same retrieval the default 29 path uses), NO scope, NO Azure.
            paths = self.scoped._be.topk(question, fetch_k)

        # Score lookup from the WARM table + WARM embedder (no reload).
        score_by_path: dict[str, float] = {}
        try:
            vec = next(iter(self._embedder.embed([question])))
            for row in self._tbl.search(vec).limit(max(fetch_k, 30)).to_list():
                vp = row.get("vault_path")
                if vp and vp not in score_by_path:
                    score_by_path[vp] = float(
                        row.get("_distance", row.get("_score", 0.0)))
        except Exception:  # noqa: BLE001
            pass

        if mentor:
            # Mentor-scoped path UNCHANGED: filter the wider pool by mentor, cut at k.
            out: list[dict] = []
            for vp in paths:
                disk = vc._resolve_to_disk(vp)
                if not disk.is_file():
                    continue
                fm, _ = vc._split_frontmatter(
                    disk.read_text(encoding="utf-8", errors="replace"))
                if fm.get("mentor") != mentor:
                    continue
                out.append({"vault_path": vp, "score": score_by_path.get(vp)})
                if len(out) >= k:
                    break
            return out

        # No mentor filter: apply the deterministic atomic-floor blend over the
        # wider pool, then annotate scores preserving the blended order.
        final = _blend_atomic_floor(paths, k, atomic_floor)
        return [{"vault_path": vp, "score": score_by_path.get(vp)} for vp in final]

    def _sources_payload(self, sources: list[dict]) -> list[dict]:
        return [
            {"slug": s["slug"], "anchor": s["anchor"],
             "mentor": s["mentor"], "score": s["score"],
             "citation": s["citation"], "source_note": s["source_note"],
             "resolves": s["resolves"]}
            for s in sources
        ]

    def answer(self, question: str, k: int = 10, mentor: str | None = None,
               scoped: bool = True, terse: bool = False,
               atomic_floor: int | None = None) -> dict:
        vc = self.vc
        t0 = time.perf_counter()
        retrieved = self._retrieve_warm(question, k, mentor, scoped, atomic_floor)
        sources = [vc.build_source(r["vault_path"], r["score"])
                   for r in retrieved]
        t_ret = time.perf_counter()
        answer = vc.synthesize(question, sources, terse=terse)  # ONE Azure call
        t_gen = time.perf_counter()
        return {
            "question": question, "mentor": mentor, "scoped": scoped,
            "terse": terse, "k": k,
            "answer": answer,
            "azure_calls": 1 + (1 if scoped else 0),
            "retrieve_ms": round((t_ret - t0) * 1000, 1),
            "generate_ms": round((t_gen - t_ret) * 1000, 1),
            "sources": self._sources_payload(sources),
        }

    def answer_stream(self, question: str, k: int = 10, mentor: str | None = None,
                      scoped: bool = True, terse: bool = False,
                      atomic_floor: int | None = None):
        """Generator for the streaming /answer path. First yields a ('meta', dict)
        tuple (retrieval done, sources + timings known, generation NOT started),
        then yields ('delta', str) for each Azure token chunk, then ('done', dict)
        with final timings. Retrieval is warm; only token-generation streams."""
        vc = self.vc
        t0 = time.perf_counter()
        retrieved = self._retrieve_warm(question, k, mentor, scoped, atomic_floor)
        sources = [vc.build_source(r["vault_path"], r["score"])
                   for r in retrieved]
        t_ret = time.perf_counter()
        retrieve_ms = round((t_ret - t0) * 1000, 1)
        yield ("meta", {
            "question": question, "mentor": mentor, "scoped": scoped,
            "terse": terse, "k": k,
            "azure_calls": 1 + (1 if scoped else 0),
            "retrieve_ms": retrieve_ms,
            "sources": self._sources_payload(sources),
        })
        for delta in vc.synthesize_stream(question, sources, terse=terse):
            yield ("delta", delta)
        t_gen = time.perf_counter()
        yield ("done", {
            "generate_ms": round((t_gen - t_ret) * 1000, 1),
            "total_ms": round((t_gen - t0) * 1000, 1),
        })


# ---------------------------------------------------------------------------
# HTTP surface (stdlib only)
# ---------------------------------------------------------------------------

def make_handler(brain: WarmBrain):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, *a):  # quiet
            pass

        def _send(self, code: int, payload: dict):
            body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def _read_json(self) -> dict:
            n = int(self.headers.get("Content-Length") or 0)
            if not n:
                return {}
            return json.loads(self.rfile.read(n).decode("utf-8") or "{}")

        def _send_sse_event(self, event: str, data: dict) -> None:
            """Write one SSE event as a chunked-transfer chunk and flush, so the
            client sees each token as it is generated (not after the full body)."""
            block = (f"event: {event}\n"
                     f"data: {json.dumps(data, ensure_ascii=False)}\n\n"
                     ).encode("utf-8")
            self.wfile.write(f"{len(block):X}\r\n".encode("ascii"))
            self.wfile.write(block)
            self.wfile.write(b"\r\n")
            self.wfile.flush()

        def _stream_answer(self, req: dict) -> None:
            """Chunked-transfer SSE response for POST /answer {"stream": true}."""
            t0 = time.perf_counter()
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream; charset=utf-8")
            self.send_header("Cache-Control", "no-cache")
            self.send_header("Transfer-Encoding", "chunked")
            self.end_headers()
            try:
                _af = req.get("atomic_floor")
                gen = brain.answer_stream(
                    req["question"], k=int(req.get("k", 10)),
                    mentor=req.get("mentor"),
                    scoped=bool(req.get("scoped", True)),
                    terse=bool(req.get("terse", False)),
                    atomic_floor=None if _af is None else int(_af))
                for kind, data in gen:
                    if kind == "meta":
                        data["server_ms_to_meta"] = round(
                            (time.perf_counter() - t0) * 1000, 1)
                    self._send_sse_event(kind, data)
            except Exception as exc:  # noqa: BLE001
                try:
                    self._send_sse_event("error", {"error": repr(exc)})
                except Exception:  # noqa: BLE001
                    pass
            # terminating zero-length chunk
            try:
                self.wfile.write(b"0\r\n\r\n")
                self.wfile.flush()
            except Exception:  # noqa: BLE001
                pass

        def do_GET(self):
            if self.path.rstrip("/") == "/health":
                self._send(200, {"ok": True, "warm": brain.boot_ms,
                                 "rerank_loaded": brain._reranker is not None})
            else:
                self._send(404, {"error": "not found"})

        def do_POST(self):
            try:
                req = self._read_json()
            except Exception as exc:  # noqa: BLE001
                self._send(400, {"error": f"bad json: {exc}"})
                return
            path = self.path.rstrip("/")
            # Streaming branch: chunked SSE, written directly (no _send wrapper).
            if path == "/answer" and bool(req.get("stream", False)):
                try:
                    self._stream_answer(req)
                except KeyError as exc:
                    self._send(400, {"error": f"missing field {exc}"})
                return
            t0 = time.perf_counter()
            try:
                if path == "/consult":
                    out = brain.consult(
                        req["company"], req["model"], req["step"],
                        entities=req.get("entities") or [],
                        k=int(req.get("k", 8)),
                        corpus=req.get("corpus") or "binding")
                elif path == "/answer":
                    _af = req.get("atomic_floor")
                    out = brain.answer(
                        req["question"], k=int(req.get("k", 10)),
                        mentor=req.get("mentor"),
                        scoped=bool(req.get("scoped", True)),
                        terse=bool(req.get("terse", False)),
                        atomic_floor=None if _af is None else int(_af))
                else:
                    self._send(404, {"error": "not found"})
                    return
            except KeyError as exc:
                self._send(400, {"error": f"missing field {exc}"})
                return
            except Exception as exc:  # noqa: BLE001
                self._send(500, {"error": repr(exc)})
                return
            out["server_ms"] = round((time.perf_counter() - t0) * 1000, 1)
            self._send(200, out)

    return Handler


class _ReuseThreadingHTTPServer(ThreadingHTTPServer):
    """ADDITIVE: identical to ThreadingHTTPServer but sets SO_REUSEADDR and (on
    3.11+) SO_REUSEPORT before bind, so a launchd respawn can rebind 127.0.0.1
    while the prior process's socket is still in TIME_WAIT (root-cause fix for
    the Errno-48 restart flap). Behavior is otherwise unchanged."""
    allow_reuse_address = True
    allow_reuse_port = True


def serve(host: str, port: int) -> int:
    print(f"[brain-server] booting warm brain (one-time cold tax)...",
          file=sys.stderr, flush=True)
    brain = WarmBrain()
    print(f"[brain-server] warm in {brain.boot_ms['total_boot']} ms "
          f"({brain.boot_ms}); listening on http://{host}:{port}",
          file=sys.stderr, flush=True)
    httpd = _ReuseThreadingHTTPServer((host, port), make_handler(brain))
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        print("\n[brain-server] shutting down", file=sys.stderr)
    return 0


# ---------------------------------------------------------------------------
# Thin client
# ---------------------------------------------------------------------------

class BrainClient:
    def __init__(self, host: str = DEFAULT_HOST, port: int = DEFAULT_PORT,
                 timeout: int = 300) -> None:
        self.base = f"http://{host}:{port}"
        self.timeout = timeout

    def _post(self, path: str, payload: dict) -> dict:
        req = urllib.request.Request(
            self.base + path, data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json"}, method="POST")
        with urllib.request.urlopen(req, timeout=self.timeout) as r:
            return json.loads(r.read().decode())

    def health(self) -> dict:
        with urllib.request.urlopen(self.base + "/health", timeout=10) as r:
            return json.loads(r.read().decode())

    def consult(self, company, model, step, entities=None, k=8,
                corpus="binding") -> dict:
        return self._post("/consult", {
            "company": company, "model": model, "step": step,
            "entities": entities or [], "k": k, "corpus": corpus})

    def answer(self, question, k=10, mentor=None, scoped=True,
               terse=False) -> dict:
        return self._post("/answer", {
            "question": question, "k": k, "mentor": mentor, "scoped": scoped,
            "terse": terse})

    def answer_stream(self, question, k=10, mentor=None, scoped=True,
                      terse=False):
        """Consume the streaming /answer SSE response. Yields (kind, data)
        tuples: ('meta', dict) once, then ('delta', str) per token chunk, then
        ('done', dict). Parses the chunked SSE the server writes; urllib's
        response iterator transparently de-chunks the transfer-encoding."""
        payload = {"question": question, "k": k, "mentor": mentor,
                   "scoped": scoped, "terse": terse, "stream": True}
        req = urllib.request.Request(
            self.base + "/answer", data=json.dumps(payload).encode(),
            headers={"Content-Type": "application/json",
                     "Accept": "text/event-stream"}, method="POST")
        resp = urllib.request.urlopen(req, timeout=self.timeout)
        event = None
        try:
            for raw in resp:
                line = raw.decode("utf-8", errors="replace").rstrip("\n")
                if line.startswith("event:"):
                    event = line[len("event:"):].strip()
                elif line.startswith("data:"):
                    data = json.loads(line[len("data:"):].strip())
                    if event == "delta":
                        yield ("delta", data)
                    else:
                        yield (event or "data", data)
                    event = None
        finally:
            resp.close()


# ---------------------------------------------------------------------------
# Self-test (boots in-process; verifies a real consult + real cited answer)
# ---------------------------------------------------------------------------

def selftest(with_answer: bool) -> int:
    t0 = time.perf_counter()
    brain = WarmBrain()
    boot = (time.perf_counter() - t0) * 1000
    print(f"BOOT (cold tax, paid once): {boot:.1f} ms  {brain.boot_ms}")

    print("\n-- warm scoped consult (bank / conviction) x3 --")
    for i in range(3):
        t = time.perf_counter()
        r = brain.consult("BSE Ltd", "bank", "conviction", k=8)
        dt = (time.perf_counter() - t) * 1000
        print(f"  run{i}: {dt:.1f} ms  route={r['route']} "
              f"azure={r['azure_calls']} principles={len(r['principles'])} "
              f"retrieve_ms={r['retrieve_ms']}")
    print(f"  sample principle: {r['principles'][0]['citation']} -> "
          f"{r['principles'][0]['claim'][:70]}")

    if with_answer:
        q = ("Should I buy or hold BSE Ltd - exchange moat (BSE StAR MF) vs "
             "cyclical derivative volumes and SEBI pressure; what would "
             "Buffett/Munger say about durability and margin of safety?")

        print("\n-- warm free-form cited buy/hold answer (BSE, blocking) --")
        t = time.perf_counter()
        a = brain.answer(q, k=10)
        dt = (time.perf_counter() - t) * 1000
        allres = all(s["resolves"] for s in a["sources"])
        print(f"  total: {dt:.1f} ms  azure={a['azure_calls']} "
              f"retrieve_ms={a['retrieve_ms']} generate_ms={a['generate_ms']}")
        print(f"  sources={len(a['sources'])} all_resolve={allres} "
              f"answer_chars={len(a['answer'])}")
        print(f"  answer excerpt: {a['answer'][:240].replace(chr(10),' ')}...")

        print("\n-- warm STREAMING cited answer (BSE) — TTFT --")
        t = time.perf_counter()
        ttft = None
        chunks = 0
        text = ""
        for kind, data in brain.answer_stream(q, k=10):
            if kind == "delta":
                if ttft is None:
                    ttft = (time.perf_counter() - t) * 1000
                chunks += 1
                text += data
        total = (time.perf_counter() - t) * 1000
        print(f"  TTFT: {ttft:.1f} ms  total: {total:.1f} ms  chunks: {chunks} "
              f"answer_chars: {len(text)}")

        print("\n-- warm TERSE verdict (BSE) --")
        t = time.perf_counter()
        tv = brain.answer(q, k=10, terse=True)
        dtt = (time.perf_counter() - t) * 1000
        tallres = all(s["resolves"] for s in tv["sources"])
        print(f"  total: {dtt:.1f} ms  generate_ms={tv['generate_ms']} "
              f"answer_chars={len(tv['answer'])} all_resolve={tallres}")
        print(f"  verdict:\n{tv['answer']}")
    return 0


def main() -> int:
    ap = argparse.ArgumentParser(description="Warm-query service for the brain.")
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("serve")
    s.add_argument("--host", default=DEFAULT_HOST)
    s.add_argument("--port", type=int, default=DEFAULT_PORT)
    t = sub.add_parser("selftest")
    t.add_argument("--answer", action="store_true",
                   help="also run a real Azure cited-answer query")

    # Convenience client shims that hit the RUNNING daemon (no boot tax).
    c = sub.add_parser("consult", help="warm structured consult via the daemon")
    c.add_argument("company")
    c.add_argument("model")
    c.add_argument("step")
    c.add_argument("--entities", nargs="*", default=None)
    c.add_argument("--k", type=int, default=8)
    c.add_argument("--port", type=int, default=DEFAULT_PORT)

    k = sub.add_parser("ask", help="warm cited answer via the daemon")
    k.add_argument("question")
    k.add_argument("--k", type=int, default=10)
    k.add_argument("--mentor", default=None)
    k.add_argument("--scoped", action="store_true")
    k.add_argument("--terse", action="store_true")
    k.add_argument("--stream", action="store_true",
                   help="stream tokens to stdout as they arrive")
    k.add_argument("--port", type=int, default=DEFAULT_PORT)

    args = ap.parse_args()
    if args.cmd == "serve":
        return serve(args.host, args.port)
    if args.cmd == "selftest":
        return selftest(args.answer)
    if args.cmd == "consult":
        cl = BrainClient(port=args.port)
        out = cl.consult(args.company, args.model, args.step,
                         entities=args.entities, k=args.k)
        print(json.dumps(out, indent=2, ensure_ascii=False))
        return 0
    if args.cmd == "ask":
        cl = BrainClient(port=args.port)
        if args.stream:
            t0 = time.perf_counter()
            ttft = None
            try:
                for kind, data in cl.answer_stream(
                        args.question, k=args.k, mentor=args.mentor,
                        scoped=args.scoped, terse=args.terse):
                    if kind == "meta":
                        print(f"[retrieve_ms={data['retrieve_ms']} "
                              f"sources={len(data['sources'])}]\n",
                              file=sys.stderr, flush=True)
                    elif kind == "delta":
                        if ttft is None:
                            ttft = (time.perf_counter() - t0) * 1000
                            print(f"[TTFT {ttft:.0f} ms]\n", file=sys.stderr,
                                  flush=True)
                        sys.stdout.write(data)
                        sys.stdout.flush()
                    elif kind == "done":
                        print(f"\n\n[generate_ms={data['generate_ms']} "
                              f"total_ms={data['total_ms']}]", file=sys.stderr)
            except BrokenPipeError:
                # Downstream consumer (e.g. `| head`) closed the pipe; exit clean.
                try:
                    sys.stdout.close()
                except Exception:  # noqa: BLE001
                    pass
                return 0
            return 0
        out = cl.answer(args.question, k=args.k, mentor=args.mentor,
                        scoped=args.scoped, terse=args.terse)
        print(out["answer"])
        print("\nSources:", file=sys.stderr)
        for s in out["sources"]:
            print(f"  - {s['citation']}  resolves={s['resolves']}",
                  file=sys.stderr)
        return 0
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
