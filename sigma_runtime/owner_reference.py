"""Read-only owner reference catalogue and bounded advisory command routing.

The reference list is not an admission policy or an executable URL allowlist.
No network, model, filesystem mutation or external action is performed here.
"""
from __future__ import annotations

import json
import re
import sqlite3
import copy
from datetime import date
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = ROOT / "headquarters" / "scouter" / "owner_reference.json"
MAX_PROMPT = 3000
SCOUTER_CATALOG = ROOT / "headquarters" / "scouter" / "catalog.yaml"
COST_MODELS = {"free_reference", "open_source_self_hosted", "freemium", "paid_subscription", "paid_usage", "paid_quote", "unknown"}
ENTRY_KINDS = {"link", "repository", "prompt", "model", "api"}
PUBLIC_ENTRY_FIELDS = {"id", "kind", "name", "url", "platform", "prompt", "use", "how_to_use", "cost_model", "pricing_url", "checked_on", "workflow_ids", "tags", "visibility", "state", "provenance", "guide"}
ADVISORY_BOUNDARY = (
    "Provide advisory text only. Do not claim to have executed external actions, "
    "booked travel, generated media, deployed code, sent messages, or changed accounts. "
    "Use verified sources when available; otherwise mark evidence gaps. "
)
WELLNESS_BOUNDARY = (
    "Do not provide restrictive diets, dangerous exercise, rapid weight-loss targets, "
    "or personalised diagnosis or treatment. Encourage appropriate professional support "
    "when needed and safe age-appropriate wellbeing guidance. "
)


class OwnerReferenceCatalog:
    """Static, repository-owned references; never auto-fetch or auto-approve them."""

    def __init__(self, path: Path = DEFAULT_CATALOG):
        self.data = json.loads(path.read_text(encoding="utf-8"))
        if self.data.get("schema_version") != 1:
            raise ValueError("Unsupported owner reference schema")
        for kind, count in (("commands", 99), ("sources", 50), ("stack", 31)):
            records = self.data.get(kind)
            if not isinstance(records, list) or len(records) < count:
                raise ValueError(f"Invalid {kind} count")
            if [item.get("id") for item in records] != list(range(1, len(records) + 1)):
                raise ValueError(f"Invalid {kind} identifiers")
        self.commands = self.data["commands"]
        names = [item["command"] for item in self.commands]
        if len(set(names)) != len(names) or any(
            not name.startswith("//") or name != name.lower() for name in names
        ):
            raise ValueError("Invalid or duplicate command")
        for source in self.data["sources"]:
            parsed = urlsplit(source["url"])
            if (parsed.scheme != "https" or not parsed.hostname
                    or parsed.username or parsed.password
                    or source["state"] != "REFERENCE_ONLY_UNVERIFIED"):
                raise ValueError("Invalid or activated reference")
        if len({item["url"] for item in self.data["sources"]}) != len(self.data["sources"]):
            raise ValueError("Duplicate sources")
        if len({item["name"] for item in self.data["stack"]}) != len(self.data["stack"]):
            raise ValueError("Duplicate stack entries")
        if any(item["state"] != "EVALUATION_ONLY" for item in self.data["stack"]):
            raise ValueError("Reference catalogue cannot activate stack providers")
        self.workflows = self.data.get("workflows")
        if not isinstance(self.workflows, list) or not self.workflows:
            raise ValueError("Workflow definitions missing")
        ids = [item["id"] for item in self.workflows]
        if len(ids) != len(set(ids)):
            raise ValueError("Duplicate workflow identifier")
        for workflow in self.workflows:
            if (not workflow["keywords"] or not workflow["steps"]
                    or not set(workflow["source_ids"]).issubset(range(1, len(self.data["sources"]) + 1))
                    or not set(workflow["stack_ids"]).issubset(range(1, len(self.data["stack"]) + 1))
                    or not set(workflow["commands"]).issubset(names)):
                raise ValueError("Invalid workflow reference")
        if set().union(*(set(w["source_ids"]) for w in self.workflows)) != set(range(1, len(self.data["sources"]) + 1)):
            raise ValueError("Every source must be discoverable from a workflow")

        self.entries = self.data.get("entries", [])
        if not isinstance(self.entries, list):
            raise ValueError("Entries must be a list")
        if [item.get("id") for item in self.entries] != list(range(1, len(self.entries) + 1)):
            raise ValueError("Invalid entry identifiers")
        self._validate_entries()

    @staticmethod
    def canonical_url(url: str) -> str:
        """Only plain public HTTPS links; no credentials, tracking, signed URLs or fragments."""
        if not isinstance(url, str) or len(url) > 1024 or any(c.isspace() or ord(c) < 32 for c in url):
            raise ValueError("Invalid public URL")
        parsed = urlsplit(url)
        if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password
                or parsed.query or parsed.fragment or parsed.port not in (None, 443)
                or not re.fullmatch(r"[a-zA-Z0-9.-]+", parsed.hostname)
                or "." not in parsed.hostname
                or parsed.hostname.endswith((".local", ".internal", ".localhost", ".test", ".invalid"))
                or re.fullmatch(r"\d+(?:\.\d+){3}", parsed.hostname)
                or parsed.hostname.lower() == "localhost"):
            raise ValueError("Provide a public HTTPS URL without credentials, query or fragment")
        host = parsed.hostname.lower()
        path = parsed.path.rstrip("/")
        if host == "github.com":
            path = path.removesuffix(".git").lower()
        return "https://" + host + path

    def _validate_entries(self) -> None:
        seen_url = set()
        for item in self.data["sources"] + self.data["stack"]:
            if item.get("url"):
                try:
                    seen_url.add(self.canonical_url(item["url"]))
                except ValueError:
                    pass  # Earlier seed metadata remains reference-only.
        seen_prompts = set()
        workflow_ids = {w["id"] for w in self.workflows}
        for entry in self.entries:
            if set(entry) - PUBLIC_ENTRY_FIELDS:
                raise ValueError("Unexpected entry fields; private metadata is not accepted")
            if (entry.get("kind") not in ENTRY_KINDS
                    or entry.get("visibility") != "public_candidate"
                    or entry.get("state") != "REFERENCE_ONLY_UNVERIFIED"
                    or entry.get("cost_model") not in COST_MODELS):
                raise ValueError("Invalid or activated entry")
            for key in ("name", "use", "how_to_use", "provenance"):
                if not isinstance(entry.get(key), str) or not entry[key].strip() or len(entry[key]) > 1500:
                    raise ValueError(f"Invalid entry {key}")
            if (not isinstance(entry.get("tags"), list) or not entry["tags"]
                    or any(not isinstance(t, str) or not t.strip() or len(t) > 80 for t in entry["tags"])
                    or not isinstance(entry.get("workflow_ids"), list)
                    or not entry["workflow_ids"]
                    or not set(entry["workflow_ids"]).issubset(workflow_ids)):
                raise ValueError("Entry requires tags and valid workflow IDs")
            if "guide" in entry:
                self._validate_guide(entry["guide"])
            date.fromisoformat(entry["checked_on"])
            if entry.get("pricing_url"):
                self.canonical_url(entry["pricing_url"])
            if entry["kind"] == "prompt":
                for key in ("platform", "prompt"):
                    if not isinstance(entry.get(key), str) or not entry[key].strip() or len(entry[key]) > MAX_PROMPT:
                        raise ValueError(f"Invalid prompt {key}")
                prompt_key = (" ".join(entry["platform"].casefold().split()),
                              " ".join(entry["prompt"].casefold().split()))
                if prompt_key in seen_prompts:
                    raise ValueError("Duplicate prompt")
                seen_prompts.add(prompt_key)
                if entry.get("url"):
                    self.canonical_url(entry["url"])
            else:
                url = self.canonical_url(entry.get("url"))
                if url in seen_url:
                    raise ValueError("Duplicate resource URL")
                seen_url.add(url)
                if entry["kind"] == "repository":
                    parts = urlsplit(url).path.strip("/").split("/")
                    if urlsplit(url).hostname != "github.com" or len(parts) != 2 or not all(parts):
                        raise ValueError("Repository entries require the public GitHub repository root URL")

    @classmethod
    def _validate_guide(cls, guide: dict) -> None:
        list_fields = {"advantages", "limitations", "setup_steps", "use_cases", "compatible_ai", "alternatives"}
        if not isinstance(guide, dict) or set(guide) != list_fields | {"prompt_idea"}:
            raise ValueError("Invalid resource guide fields")
        for key in list_fields:
            values = guide[key]
            if not isinstance(values, list) or len(values) > 8 or (key != "alternatives" and not values):
                raise ValueError("Invalid resource guide list")
            for value in values:
                if not isinstance(value, str) or not value.strip() or len(value) > 600:
                    raise ValueError("Invalid resource guide value")
                if key == "alternatives":
                    cls.canonical_url(value)
        if not isinstance(guide["prompt_idea"], str) or not 1 <= len(guide["prompt_idea"]) <= MAX_PROMPT:
            raise ValueError("Invalid resource guide prompt")

    def public_detail(self, identifier: str) -> dict:
        """Exact resource lookup; no network access, fabricated claims or tool execution."""
        if not isinstance(identifier, str) or not 1 <= len(identifier.strip()) <= 1024:
            raise ValueError("Provide a resource name or URL")
        identifier = identifier.strip()
        try:
            url = self.canonical_url(identifier)
        except ValueError:
            url = None
        matches = []
        for row in self._public_records():
            if url and row.get("url"):
                try:
                    match = self.canonical_url(row["url"]) == url
                except ValueError:
                    match = False
            else:
                match = row.get("name", "").casefold() == identifier.casefold()
            if match:
                matches.append(row)
        if not matches:
            raise ValueError("Resource not found")
        # Same resource may be indexed in multiple layers; never silently select
        # among distinct prompt/technology records sharing a display name.
        if len(matches) > 1:
            preferred = [r for r in matches if "guide" in r]
            if len(preferred) == 1 and url:
                matches = preferred
            else:
                raise ValueError("Ambiguous resource; specify the exact URL or search results")
        resource = self._public_projection(matches[0])
        guide = resource.pop("guide", None)
        if guide is None:
            guide = {
                "advantages": [], "limitations": ["Feature, cost, rights and security evidence require review."],
                "setup_steps": [resource.get("how_to_use") or "Read the process and identify prerequisites.",
                                "Check the current official instructions; start with a non-sensitive test."],
                "use_cases": [resource.get("use", "Review the resource for your task.")],
                "compatible_ai": [], "alternatives": [],
                "prompt_idea": resource.get("prompt") or
                    "Help me evaluate this reference for [task]. Use the official documentation, list prerequisites, "
                    "costs, risks and a reversible test. Do not assume compatibility or execute commands.",
            }
            status = "GUIDANCE_TEMPLATE_NEEDS_REVIEW"
        else:
            status = "EDITORIAL_GUIDE_NOT_EXECUTION_VERIFIED"
        return {"state": "PUBLIC_CATALOGUE_PREVIEW", "resource": resource,
                "guide_status": status, "guide": guide,
                "source_checked_on": resource.get("checked_on"),
                "independently_tested": False,
                "caveat": "Source check and editorial guidance do not prove current pricing, licence, safety, "
                          "availability, compatibility or successful installation. Compare alternatives against your requirements."}

    @staticmethod
    def _public_projection(row: dict) -> dict:
        allowed = {"kind", "name", "url", "use", "how_to_use", "cost_model", "pricing_url",
                   "checked_on", "platform", "prompt", "process", "tags", "state",
                   "provenance", "licence_recorded", "guide"}
        return {key: copy.deepcopy(value) for key, value in row.items() if key in allowed}

    @staticmethod
    def _cost_matches(model: str, cost: str) -> bool:
        if cost == "all":
            return True
        if cost == "free":
            return model in {"free_reference", "open_source_self_hosted", "freemium"}
        if cost == "paid":
            return model in {"freemium", "paid_subscription", "paid_usage", "paid_quote"}
        if cost == "unknown":
            return model == "unknown"
        raise ValueError("Unknown cost filter")

    def scouter_repositories(self) -> list[dict]:
        """Read canonical Scouter records without copying internal portfolio metadata."""
        data = json.loads(SCOUTER_CATALOG.read_text(encoding="utf-8"))
        result = []
        owner_urls = {self.canonical_url(e["url"]) for e in self.entries if e["kind"] == "repository"}
        for candidate in data.get("candidates", []):
            try:
                url = self.canonical_url(candidate.get("upstream"))
            except ValueError:
                continue
            if urlsplit(url).hostname != "github.com" or len(urlsplit(url).path.strip("/").split("/")) != 2:
                continue
            if url in owner_urls:
                continue
            result.append({
                "kind": "repository", "id": candidate["id"], "name": candidate["name"],
                "url": url, "use": candidate["what_it_does"],
                "how_to_use": "Read the current upstream documentation and verify licence, maintenance, dependencies, costs and security before adoption.",
                "cost_model": "unknown", "licence_recorded": candidate.get("licence"),
                "checked_on": candidate.get("verified_on"),
                "state": "REFERENCE_ONLY_UNVERIFIED",
                "provenance": "Existing Scouter reference; historical metadata, not current public approval.",
                "tags": [candidate.get("category", "")],
            })
        return result

    def matching_entries(self, task: str, workflows: list[dict]) -> list[dict]:
        ids = {w["id"] for w in workflows}
        return [copy.deepcopy(entry) for entry in self.entries if
                ids.intersection(entry["workflow_ids"])
                or self._mentions(task, entry["name"])
                or any(self._mentions(task, tag) for tag in entry["tags"])]

    def stage_entries(self, batch: list[dict], output: Path, *, public_only_confirmed: bool) -> int:
        """Prepare a new reviewable candidate file; do not overwrite canonical data or publish."""
        if not public_only_confirmed or not isinstance(batch, list) or not 1 <= len(batch) <= 50:
            raise ValueError("Confirm public-only metadata and supply 1–50 entries")
        data = copy.deepcopy(self.data)
        data.setdefault("entries", [])
        existing_repos = {r["url"] for r in self.scouter_repositories()}
        for item in batch:
            if not isinstance(item, dict) or set(item) - (PUBLIC_ENTRY_FIELDS - {"id", "visibility", "state"}):
                raise ValueError("Unexpected intake fields; use public metadata schema")
            if item.get("kind") == "repository" and self.canonical_url(item.get("url")) in existing_repos:
                raise ValueError("Repository is already in the Scouter catalogue")
            data["entries"].append({**item, "id": len(data["entries"]) + 1,
                                    "visibility": "public_candidate", "state": "REFERENCE_ONLY_UNVERIFIED"})
        output = Path(output)
        with output.open("x", encoding="utf-8") as handle:
            try:
                json.dump(data, handle, ensure_ascii=False, indent=2)
                handle.write("\n")
                handle.flush()
                OwnerReferenceCatalog(output)  # entire candidate must validate
            except Exception:
                output.unlink(missing_ok=True)
                raise
        return len(batch)

    def public_recommend(self, task: str, cost: str = "all", platform: str = "") -> dict:
        """Public-facing preview. No private runtime, project mappings or account data."""
        if cost not in {"all", "free", "paid", "unknown"}:
            raise ValueError("Unknown cost filter")
        result = self.recommend(task)
        # Only explicitly public-safe fields from the old seed and new candidates.
        links = [{"kind": "link", "url": x["url"], "use": x["use"], "cost_model": "unknown",
                  "state": "REFERENCE_ONLY_UNVERIFIED"} for x in result["links"]]
        links.extend({"kind": "link", "url": x["url"], "name": x["name"],
                      "use": "Provider or project website; check current features and terms.",
                      "cost_model": "unknown", "state": "REFERENCE_ONLY_UNVERIFIED"}
                     for x in result["tools"] if x.get("url"))
        public_entries = [
            {key: value for key, value in e.items() if key in PUBLIC_ENTRY_FIELDS}
            for e in result["entries"]
        ]
        repos = result["repositories"]
        candidates = [*links, *public_entries, *repos]
        resources = [item for item in candidates if self._cost_matches(item["cost_model"], cost)]
        prompts = [item for item in public_entries if item["kind"] == "prompt"
                   and (not platform or platform.casefold() in item["platform"].casefold()
                        or item["platform"] == "Any AI assistant")]
        return {
            "state": "PUBLIC_CATALOGUE_PREVIEW",
            "workflows": [{"id": w["id"], "title": w["title"], "process": [step.replace("the existing Sigma mesh and approved model routing",
                                                            "an appropriate approved model and tool routing")
                                      for step in w["process"]]}
                          for w in result["workflows"]],
            "resources": [item for item in resources if item["kind"] != "prompt"],
            "prompts": prompts,
            "prompt_ideas": [{"purpose": p["purpose"], "prompt": p["purpose"] + ". " + ADVISORY_BOUNDARY + (WELLNESS_BOUNDARY if p["command"] in {c["command"] for c in self.commands if c["category"] == "wellness"} else "") + "Task: " + task.strip()}
                             for p in result["prompt_ideas"]],
            "caveat": "Reference-only recommendations. Free reference means viewing information, not unlimited service access. "
                      "Free and paid plans, platform access, licences and suitability must be checked before use. "
                      "No resource is installed, purchased, connected or publicly released by this lookup.",
        }


    def _public_records(self) -> list[dict]:
        records = [copy.deepcopy(e) for e in self.entries]
        records.extend(self.scouter_repositories())
        records.extend({"kind": "link", "name": urlsplit(x["url"]).hostname,
                        "url": x["url"], "use": x["use"],
                        "how_to_use": "Visit the source and verify the specific content, rights and pricing.",
                        "cost_model": "unknown", "state": "REFERENCE_ONLY_UNVERIFIED", "tags": [x["topic"]]}
                       for x in self.data["sources"])
        records.extend({"kind": "tool", "name": x["name"], "url": x.get("url"),
                        "use": "Technology or service candidate: " + ", ".join(x["layers"]),
                        "how_to_use": "Inspect current documentation and compare against your task, licence and budget.",
                        "cost_model": "unknown", "state": "REFERENCE_ONLY_UNVERIFIED", "tags": x["layers"]}
                       for x in self.data["stack"])
        records.extend({"kind": "prompt", "name": x["command"].removeprefix("//").title(),
                        "platform": "Any AI assistant", "prompt": x["task"] + ". " + (WELLNESS_BOUNDARY if x["category"] == "wellness" else "") + "Task: [your task]",
                        "use": x["task"], "how_to_use": "Replace the placeholder, then edit for context and verify the response.",
                        "cost_model": "free_reference", "state": "REFERENCE_ONLY_UNVERIFIED", "tags": [x["category"]]}
                       for x in self.commands)
        records.extend({"kind": "workflow", "name": w["title"],
                        "use": "Step-by-step process", "process": [
                            step.replace("the existing Sigma mesh and approved model routing",
                                         "an appropriate approved model and tool routing") for step in w["steps"]],
                        "cost_model": "free_reference", "state": "REFERENCE_ONLY_UNVERIFIED", "tags": w["keywords"]}
                       for w in self.workflows)
        return records

    def public_search(self, query: str = "", *, kind: str = "all", cost: str = "all",
                      platform: str = "", limit: int = 25, offset: int = 0) -> dict:
        """Search the single curated reference index; no external crawling or user storage."""
        if (not isinstance(query, str) or len(query) > MAX_PROMPT
                or kind not in {"all", "link", "repository", "prompt", "tool", "workflow", "model", "api"}
                or cost not in {"all", "free", "paid", "unknown"}
                or not 1 <= limit <= 100 or offset < 0):
            raise ValueError("Invalid public search parameters")
        records = self._public_records()
        words = re.findall(r"[\w.-]+", query.casefold())
        ranked = []
        seen = set()
        for row in records:
            if kind != "all" and row["kind"] != kind:
                continue
            if not self._cost_matches(row["cost_model"], cost):
                continue
            if platform and (row["kind"] != "prompt" or (
                    platform.casefold() not in row.get("platform", "").casefold()
                    and row.get("platform") != "Any AI assistant")):
                continue
            name = row.get("name", "").casefold()
            tags = " ".join(row.get("tags", [])).casefold()
            body = " ".join(str(row.get(k, "")) for k in ("url", "use", "prompt", "platform", "how_to_use")).casefold()
            if words and not all(word in name or word in tags or word in body for word in words):
                continue
            score = sum(5 * (word in name) + 3 * (word in tags) + (word in body) for word in words)
            key = (row["kind"], row.get("url") or row.get("prompt") or row["name"])
            if key in seen:
                continue
            seen.add(key)
            ranked.append((score, self._public_projection(row)))
        ranked.sort(key=lambda row: (-row[0], row[1]["name"].casefold(), row[1]["kind"]))
        return {"state": "PUBLIC_CATALOGUE_PREVIEW", "total": len(ranked),
                "offset": offset, "limit": limit, "results": [row[1] for row in ranked[offset:offset+limit]],
                "caveat": "Search relevance is not a quality ranking. Verify current pricing, licence, safety and suitability. "
                          "Prompt content being free does not mean the chosen AI model is free."}

    @staticmethod
    def _mentions(task: str, phrase: str) -> bool:
        return bool(re.search(r"(?<!\w)" + re.escape(phrase.casefold()) + r"(?!\w)", task.casefold()))

    def recommend(self, task: str) -> dict:
        """Return all matched workflow links, processes and prompt ideas; no live lookup."""
        if not isinstance(task, str) or not task.strip() or len(task) > MAX_PROMPT:
            raise ValueError("Provide a bounded non-empty task")
        task = task.strip()
        ranked = []
        for workflow in self.workflows:
            matches = [word for word in workflow["keywords"]
                       if self._mentions(task, word)]
            if matches:
                score = sum(1 + len(word.split()) for word in matches)
                ranked.append((score, workflow, matches))
        ranked.sort(key=lambda row: (-row[0], row[1]["id"]))
        # Return the union of all explicitly matched domains. Display matched
        # keywords so ambiguous broad results are transparent, not hidden.
        sources = set()
        tools = set()
        shortcuts = set()
        workflows = []
        for score, workflow, matches in ranked:
            sources.update(workflow["source_ids"])
            tools.update(workflow["stack_ids"])
            shortcuts.update(workflow["commands"])
            workflows.append({
                "id": workflow["id"], "title": workflow["title"],
                "matched_keywords": matches, "process": workflow["steps"],
                "source_ids": workflow["source_ids"], "stack_ids": workflow["stack_ids"],
            })
        # A named URL or hostname is an explicit request even without a category keyword.
        for source in self.data["sources"]:
            if self._mentions(task, urlsplit(source["url"]).hostname):
                sources.add(source["id"])
        for provider in self.data["stack"]:
            if self._mentions(task, provider["name"]):
                tools.add(provider["id"])
        if not workflows:
            workflows.append({
                "id": "fallback", "title": "Clarify or research the task",
                "matched_keywords": [],
                "process": ["Clarify the intended deliverable and constraints.",
                            "Identify suitable primary sources and approved tools.",
                            "Verify rights, availability and current evidence before using them.",
                            "Draft an actionable plan with tests or acceptance criteria."],
                "source_ids": sorted(sources), "stack_ids": sorted(tools),
            })
            shortcuts.update({"//research", "//plan", "//checklist"})
        entries = self.matching_entries(task, workflows)
        # Match canonical Scouter repository metadata by explicit query terms; no internal portfolio fields.
        query_words = {word for word in re.findall(r"[a-z0-9]{3,}", task.casefold())
                       if word not in {"the", "and", "for", "want", "with", "use", "best", "find", "how", "that", "build", "can", "what"}}
        repos = [r for r in self.scouter_repositories()
                 if any(self._mentions(r["name"] + " " + r["use"] + " " + " ".join(r["tags"]), word)
                        for word in query_words)]
        result = {
            "entries": entries,
            "repositories": repos,
            "task": task, "state": "LOCAL_REFERENCE_RECOMMENDATION",
            "workflows": workflows,
            "links": [item for item in self.data["sources"] if item["id"] in sources],
            "tools": [item for item in self.data["stack"] if item["id"] in tools],
            "prompt_ideas": [
                {"command": item["command"], "purpose": item["task"],
                 "prompt": item["command"] + " " + task}
                for item in self.commands if item["command"] in shortcuts
            ],
            "caveat": "These are catalogue references, not live findings or approved connectors. "
                      "Check source rights, quotas, freshness and required approvals before adoption.",
        }
        return json.loads(json.dumps(result, ensure_ascii=False))

    def export_sqlite(self, path: Path) -> None:
        """Create a portable SQLite snapshot, never overwrite any existing database.

        Git-tracked JSON remains the canonical, reviewable catalogue. The snapshot
        contains public reference metadata only; no user tasks, secrets or model output.
        """
        path = Path(path)
        with path.open("xb"):
            pass
        try:
            with sqlite3.connect(path) as db:
                db.execute("CREATE TABLE catalogue (kind TEXT, id TEXT, label TEXT, "
                           "url TEXT, details TEXT NOT NULL, PRIMARY KEY (kind,id))")
                for kind, label_key in (
                    ("sources", "use"), ("stack", "name"), ("commands", "command"),
                    ("workflows", "title"), ("entries", "name"),
                ):
                    db.executemany(
                        "INSERT INTO catalogue VALUES (?, ?, ?, ?, ?)",
                        [(kind, str(item["id"]), item[label_key], item.get("url"),
                          json.dumps(item, ensure_ascii=False)) for item in self.data.get(kind, [])],
                    )
                db.executemany("INSERT INTO catalogue VALUES (?, ?, ?, ?, ?)",
                               [("repositories", str(r["id"]), r["name"], r["url"],
                                 json.dumps(r, ensure_ascii=False)) for r in self.scouter_repositories()])
                db.execute("CREATE INDEX catalogue_kind_label ON catalogue(kind,label)")
        except Exception:
            path.unlink(missing_ok=True)
            raise


    def list(self, kind: str, query: str = "") -> list[dict]:
        """Case-insensitive catalogue lookup; returns independent copies."""
        if kind not in {"commands", "sources", "stack", "entries", "repositories"}:
            raise ValueError("Unknown catalogue type")
        words = query.casefold().split()
        items = ([*self.scouter_repositories(), *[e for e in self.entries if e["kind"] == "repository"]]
                 if kind == "repositories" else self.data.get(kind, []))
        return [
            json.loads(json.dumps(item)) for item in items
            if all(word in json.dumps(item, ensure_ascii=False).casefold() for word in words)
        ]

    def expand(self, prompt: str) -> str:
        """Match exact command or command followed by whitespace, longest first.

        Unknown slash shortcuts fail closed. The user payload is not executed;
        the existing mesh receives the bounded advisory request as plain text.
        """
        raw = prompt.strip()
        if not raw.startswith("//"):
            return raw
        folded = raw.casefold()
        for item in sorted(self.commands, key=lambda row: -len(row["command"])):
            name = item["command"]
            if folded != name and not (
                folded.startswith(name) and len(raw) > len(name)
                and raw[len(name)].isspace()
            ):
                continue
            payload = raw[len(name):].strip()
            boundary = ADVISORY_BOUNDARY
            if item["category"] == "wellness":
                boundary += WELLNESS_BOUNDARY
            expanded = (
                f"Owner shortcut {name}: {item['task']}. {boundary}"
                "If necessary, ask for missing context.\nUser request:\n" + payload
            )
            if len(expanded) > MAX_PROMPT:
                raise ValueError("Expanded shortcut exceeds the bounded input size")
            return expanded
        raise ValueError("Unknown Sigma shortcut; list available shortcuts in Sigma Scouter")


def expand_owner_prompt(prompt: str) -> str:
    """Preserve normal-language requests without loading the reference catalogue."""
    if not prompt.lstrip().startswith("//"):
        return prompt.strip()
    return OwnerReferenceCatalog().expand(prompt)
