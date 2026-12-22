#!/usr/bin/env python3
"""CLI for Sigma Scouter."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sigma_runtime.scouter import ScouterPolicy, SearXNGClient
from sigma_runtime.owner_reference import OwnerReferenceCatalog


def main() -> int:
    parser = argparse.ArgumentParser(description="Sigma Scouter")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("validate", help="Validate the catalogue against strict free/unlimited rules")

    list_parser = sub.add_parser("list", help="List curated candidates")
    list_parser.add_argument("--state", choices=["ACCEPT", "FORK_CANDIDATE", "REVIEW", "REJECT"])

    shortlist_parser = sub.add_parser("shortlist", help="List owner-approved evaluation candidates by priority")
    shortlist_parser.add_argument("--decision", help="Filter owner decision such as PILOT or REFERENCE")

    sub.add_parser("queries", help="Print portfolio discovery queries")

    search_parser = sub.add_parser("search", help="Search through a configured private SearXNG endpoint")
    search_parser.add_argument("query")
    search_parser.add_argument("--limit", type=int, default=20)

    references = sub.add_parser("references", help="Search owner reference commands, sources or stack (not an approval)")
    references.add_argument("kind", choices=["commands", "sources", "stack", "entries", "repositories"])
    references.add_argument("--query", default="")

    recommend = sub.add_parser("recommend", help="Find relevant links, workflows and prompts for a task")
    recommend.add_argument("task")
    export = sub.add_parser("export-references", help="Create a new SQLite catalogue snapshot")
    export.add_argument("--db", type=Path, required=True)

    public = sub.add_parser("public-recommend", help="Preview public-safe resources and prompts")
    public.add_argument("task")
    public.add_argument("--cost", choices=["all", "free", "paid", "unknown"], default="all")
    public.add_argument("--platform", default="")
    intake = sub.add_parser("stage-intake", help="Validate new public entries into a new reviewable file")
    intake.add_argument("--batch", type=Path, required=True)
    intake.add_argument("--output", type=Path, required=True)
    intake.add_argument("--confirm-public-only", action="store_true")

    public_search = sub.add_parser("public-search", help="Search the unified public catalogue preview")
    public_search.add_argument("query", nargs="?", default="")
    public_search.add_argument("--kind", choices=["all", "link", "repository", "prompt", "tool", "workflow", "model", "api"], default="all")
    public_search.add_argument("--cost", choices=["all", "free", "paid", "unknown"], default="all")
    public_search.add_argument("--platform", default="")
    public_search.add_argument("--limit", type=int, default=25)
    public_search.add_argument("--offset", type=int, default=0)

    details = sub.add_parser("public-detail", help="Show an original usage guide for a named resource")
    details.add_argument("identifier")
    discovery = sub.add_parser("discover-public", help="Collect bounded API metadata into a private review queue")
    discovery.add_argument("--source", choices=["all", "github", "huggingface"], default="all")
    discovery.add_argument("--queue", type=Path, required=True)
    discovery.add_argument("--confirm-public-only", action="store_true")
    sub.add_parser("discovery-sources", help="Show approved and held discovery sources")

    args = parser.parse_args()
    if args.command == "discovery-sources":
        from sigma_runtime.knowledge_discovery import SOURCES
        print(json.dumps(SOURCES, indent=2))
        return 0
    if args.command == "discover-public":
        from sigma_runtime.knowledge_discovery import collect, update_queue
        if not args.confirm_public_only:
            parser.error("Confirm public metadata collection with --confirm-public-only")
        if not args.queue.name.endswith(".review-queue.json"):
            parser.error("Use a dedicated *.review-queue.json path")
        catalog = OwnerReferenceCatalog()
        # The reviewed catalogue is never written by this command.
        summary = update_queue(args.queue, collect(catalog, source=args.source), catalog)
        print(json.dumps(summary, indent=2))
        return 0 if summary["runs"] and all(r["status"] == "OK" for r in summary["runs"]) else 1
    if args.command == "public-detail":
        print(json.dumps(OwnerReferenceCatalog().public_detail(args.identifier), indent=2, ensure_ascii=False))
        return 0
    if args.command == "public-search":
        print(json.dumps(OwnerReferenceCatalog().public_search(
            args.query, kind=args.kind, cost=args.cost, platform=args.platform,
            limit=args.limit, offset=args.offset), indent=2, ensure_ascii=False))
        return 0
    if args.command == "public-recommend":
        print(json.dumps(OwnerReferenceCatalog().public_recommend(args.task, args.cost, args.platform),
                         indent=2, ensure_ascii=False))
        return 0
    if args.command == "stage-intake":
        batch = json.loads(args.batch.read_text(encoding="utf-8"))
        count = OwnerReferenceCatalog().stage_entries(batch, args.output,
                                                    public_only_confirmed=args.confirm_public_only)
        print(f"Staged {count} entries for review: {args.output}")
        return 0
    if args.command == "recommend":
        print(json.dumps(OwnerReferenceCatalog().recommend(args.task), indent=2, ensure_ascii=False))
        return 0
    if args.command == "export-references":
        OwnerReferenceCatalog().export_sqlite(args.db)
        print(f"Created catalogue snapshot: {args.db}")
        return 0
    if args.command == "references":
        print(json.dumps(OwnerReferenceCatalog().list(args.kind, args.query), indent=2))
        return 0
    policy = ScouterPolicy()

    if args.command == "validate":
        decisions = policy.validate_catalog()
        failures = [d for d in decisions if d.reasons]
        for d in decisions:
            status = "OK" if not d.reasons else "CHECK"
            print(f"{status:5} {d.candidate_id:32} {d.state}")
            for reason in d.reasons:
                print(f"      - {reason}")
        return 1 if failures else 0

    if args.command == "list":
        print(yaml_dump(policy.list_candidates(args.state)))
        return 0

    if args.command == "shortlist":
        print(yaml_dump(policy.owner_shortlist(args.decision)))
        return 0

    if args.command == "queries":
        for query in policy.portfolio_queries():
            print(query)
        return 0

    if args.command == "search":
        client = SearXNGClient()
        print(json.dumps(client.search(args.query, limit=args.limit), indent=2))
        return 0

    return 2


def yaml_dump(value):
    import yaml
    return yaml.safe_dump(value, sort_keys=False, allow_unicode=True)


if __name__ == "__main__":
    raise SystemExit(main())
