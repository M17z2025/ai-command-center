"""Read-only owner reference catalogue and bounded advisory command routing.

The reference list is not an admission policy or an executable URL allowlist.
No network, model, filesystem mutation or external action is performed here.
"""
from __future__ import annotations

import json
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
            if not isinstance(records, list) or len(records) != count:
                raise ValueError(f"Invalid {kind} count")
            if [item.get("id") for item in records] != list(range(1, count + 1)):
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
        if len({item["url"] for item in self.data["sources"]}) != 50:
            raise ValueError("Duplicate sources")
        if len({item["name"] for item in self.data["stack"]}) != 31:
            raise ValueError("Duplicate stack entries")
        if any(item["state"] != "EVALUATION_ONLY" for item in self.data["stack"]):
            raise ValueError("Reference catalogue cannot activate stack providers")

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
