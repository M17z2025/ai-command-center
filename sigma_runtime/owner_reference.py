"""Read-only owner reference catalogue and bounded advisory command routing.

The reference list is not an admission policy or an executable URL allowlist.
No network, model, filesystem mutation or external action is performed here.
"""
from __future__ import annotations

import json
import re
import sqlite3
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CATALOG = ROOT / "headquarters" / "scouter" / "owner_reference.json"
MAX_PROMPT = 3000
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
        result = {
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
                    ("workflows", "title"),
                ):
                    db.executemany(
                        "INSERT INTO catalogue VALUES (?, ?, ?, ?, ?)",
                        [(kind, str(item["id"]), item[label_key], item.get("url"),
                          json.dumps(item, ensure_ascii=False)) for item in self.data[kind]],
                    )
                db.execute("CREATE INDEX catalogue_kind_label ON catalogue(kind,label)")
        except Exception:
            path.unlink(missing_ok=True)
            raise


    def list(self, kind: str, query: str = "") -> list[dict]:
        """Case-insensitive catalogue lookup; returns independent copies."""
        if kind not in {"commands", "sources", "stack"}:
            raise ValueError("Unknown catalogue type")
        words = query.casefold().split()
        return [
            json.loads(json.dumps(item)) for item in self.data[kind]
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
