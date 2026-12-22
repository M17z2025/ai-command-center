"""Bounded public metadata discovery for Scouter; never downloads or executes code.

Only approved API endpoints are called. Results go to a local review queue, not
the public catalogue. Free/paid, security and licence claims require review.
"""
from __future__ import annotations

import fcntl
import json
import os
import re
import tempfile
from datetime import date, timedelta
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import HTTPRedirectHandler, ProxyHandler, Request, build_opener

from .owner_reference import OwnerReferenceCatalog

GITHUB_API = "https://api.github.com/search/repositories"
HF_API = "https://huggingface.co/api/models"
TOPICS = ("ai-agents", "rag", "mcp", "developer-tools", "automation",
          "machine-learning", "document-processing", "web-development")
MAX_RESPONSE = 4 * 1024 * 1024
MAX_QUEUE = 10000
MAX_QUEUE_BYTES = 12 * 1024 * 1024
IDENTIFIER = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,98}/[A-Za-z0-9][A-Za-z0-9_.-]{0,98}")
SOURCES = {
    "github": {"url": GITHUB_API, "policy": "public API metadata only", "docs": "https://docs.github.com/en/rest/search/search"},
    "huggingface": {"url": HF_API, "policy": "public model identifiers only", "docs": "https://huggingface.co/docs/hub/api"},
    "futurepedia": {"url": "https://www.futurepedia.io/", "policy": "manual discovery only; automated access/reuse not verified"},
    "futuretools": {"url": "https://futuretools.io/", "policy": "manual discovery only; automated access/reuse not verified"},
    "theresanaiforthat": {"url": "https://theresanaiforthat.com/", "policy": "manual discovery only; automated access/reuse not verified"},
    "openalternative": {"url": "https://openalternative.co/", "policy": "manual discovery only; automated access/reuse not verified"},
    "alternativeto": {"url": "https://alternativeto.net/", "policy": "manual discovery only; automated access/reuse not verified"},
    "producthunt": {"url": "https://www.producthunt.com/v2/docs", "policy": "API access and commercial reuse terms require review"},
    "prompts_chat": {"url": "https://github.com/f/prompts.chat", "policy": "dataset licence and individual prompt safety review before import"},
}


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def fetch_metadata(source: str, params: dict) -> object:
    if source not in ("github", "huggingface"):
        raise ValueError("Source not enabled for automatic discovery")
    # No caller-supplied URLs, authentication, environment proxies or redirects.
    request = Request(SOURCES[source]["url"] + "?" + urlencode(params),
                      headers={"User-Agent": "SigmaKnowledgeDiscovery/1.0",
                               "Accept": "application/json"})
    opener = build_opener(NoRedirect(), ProxyHandler({}))
    with opener.open(request, timeout=15) as response:
        if response.headers.get_content_type() != "application/json":
            raise ValueError("Expected JSON metadata")
        payload = response.read(MAX_RESPONSE + 1)
    if len(payload) > MAX_RESPONSE:
        raise ValueError("Response exceeds bounded size")
    return json.loads(payload)


def known_urls(catalog: OwnerReferenceCatalog) -> set[str]:
    rows = catalog.entries + catalog.data["sources"] + catalog.data["stack"] + catalog.scouter_repositories()
    result = set()
    for row in rows:
        if row.get("url"):
            try:
                result.add(catalog.canonical_url(row["url"]))
            except ValueError:
                continue
    return result


def candidate(source: str, row: object, topic: str, checked: date) -> dict | None:
    if not isinstance(row, dict):
        return None
    if source == "github":
        if row.get("private") is not False or row.get("archived") is not False or row.get("fork") is not False:
            return None
        name = row.get("full_name")
        base = "https://github.com/"
        kind = "repository"
    elif source == "huggingface":
        if row.get("private") is not False or row.get("gated") not in (None, False):
            return None
        name = row.get("id")
        base = "https://huggingface.co/"
        kind = "model"
    else:
        raise ValueError("Unsupported source")
    if not isinstance(name, str) or not IDENTIFIER.fullmatch(name):
        return None
    if any(part in (".", "..") for part in name.split("/")):
        return None
    url = OwnerReferenceCatalog.canonical_url(base + name)
    # Keep only factual identity and discovery provenance. No scraped description,
    # README, prompt, executable command, third-party URL or free/quality claim.
    return {"url": url, "name": name, "kind": kind, "source": source, "topic": topic,
            "discovered_on": checked.isoformat(), "status": "NEEDS_EDITORIAL_REVIEW"}


def collect(catalog: OwnerReferenceCatalog, *, source: str = "all",
            checked: date | None = None, fetch=fetch_metadata) -> dict:
    if source not in ("all", "github", "huggingface"):
        raise ValueError("Unsupported source")
    checked = checked or date.today()
    topics = (TOPICS[checked.toordinal() % len(TOPICS)],
              TOPICS[(checked.toordinal() + 1) % len(TOPICS)])
    jobs = []
    if source in ("all", "github"):
        for topic in topics:
            jobs.append(("github", topic, {
                "q": f"topic:{topic} stars:>100 archived:false is:public fork:false pushed:>={(checked-timedelta(days=30)).isoformat()}",
                "sort": "updated", "order": "desc", "per_page": 30, "page": 1}))
    if source in ("all", "huggingface"):
        jobs.append(("huggingface", "models", {"sort": "lastModified", "direction": -1, "limit": 30}))
    seen = known_urls(catalog)
    results, runs = [], []
    for adapter, topic, params in jobs:
        try:
            data = fetch(adapter, params)
            rows = data.get("items") if adapter == "github" and isinstance(data, dict) else data
            if not isinstance(rows, list) or len(rows) > 100:
                raise ValueError("Unexpected metadata response")
            new = 0
            for row in rows:
                entry = candidate(adapter, row, topic, checked)
                if entry and entry["url"] not in seen:
                    seen.add(entry["url"])
                    results.append(entry)
                    new += 1
            runs.append({"source": adapter, "topic": topic, "status": "PARTIAL" if
                         isinstance(data, dict) and data.get("incomplete_results") else "OK",
                         "returned": len(rows), "new": new})
        except HTTPError as exc:
            runs.append({"source": adapter, "topic": topic, "status": "HTTP_ERROR", "code": exc.code})
            # Stop remaining calls to this host for quota/permission failures.
            if exc.code in (401, 403, 429):
                break
        except (URLError, OSError, ValueError, RecursionError):
            runs.append({"source": adapter, "topic": topic, "status": "FETCH_OR_PARSE_FAILED"})
    return {"checked_on": checked.isoformat(), "runs": runs, "candidates": results,
            "status": "NEEDS_EDITORIAL_REVIEW"}


def update_queue(path: Path, report: dict, catalog: OwnerReferenceCatalog) -> dict:
    """Serialize concurrent writers and replace atomically; canonical data is unchanged."""
    path = Path(path)
    # Only dedicated queue paths, not a catalogue, database, or source file.
    if not path.name.endswith(".review-queue.json"):
        raise ValueError("Use a dedicated *.review-queue.json file")
    known = known_urls(catalog)
    with path.with_suffix(".lock").open("a", encoding="utf-8") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        pending = {}
        if path.exists():
            if path.stat().st_size > MAX_QUEUE_BYTES:
                raise ValueError("Review queue too large; resolve pending candidates")
            old = json.loads(path.read_text(encoding="utf-8"))
            if old.get("schema_version") != 1 or not isinstance(old.get("pending"), list):
                raise ValueError("Invalid review queue")
            pending = {x["url"]: x for x in old["pending"] if x["url"] not in known}
        before = len(pending)
        for entry in report["candidates"]:
            # The queue is untrusted local triage material, never public search.
            if entry["url"] not in known:
                pending.setdefault(entry["url"], entry)
        if len(pending) > MAX_QUEUE:
            raise ValueError("Review queue full; resolve pending candidates")
        summary = {"checked_on": report["checked_on"], "runs": report["runs"],
                   "new_pending": len(pending) - before, "pending": len(pending)}
        content = {"schema_version": 1, "pending": list(pending.values()), "last_run": summary}
        tmp = None
        try:
            with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                             prefix=".knowledge-", delete=False) as handle:
                tmp = Path(handle.name)
                json.dump(content, handle, ensure_ascii=False, indent=2)
                handle.flush()
                os.fsync(handle.fileno())
            if tmp.stat().st_size > MAX_QUEUE_BYTES:
                raise ValueError("Review queue exceeds size limit")
            os.replace(tmp, path)
        finally:
            if tmp:
                tmp.unlink(missing_ok=True)
        return summary
