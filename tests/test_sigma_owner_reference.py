from pathlib import Path
import copy
import json
import tempfile
import sqlite3
import unittest

from sigma_runtime.owner_reference import OwnerReferenceCatalog, expand_owner_prompt
from sigma_runtime.owner_pa import SigmaMitzPA


class FakeMesh:
    def __init__(self):
        self.calls = []

    def run(self, prompt, **kwargs):
        self.calls.append((prompt, kwargs))
        return {"id": "fixture", "status": "COMPLETE", "final_output": "Advice only"}


class OwnerReferenceTests(unittest.TestCase):
    def setUp(self):
        self.catalog = OwnerReferenceCatalog()

    def test_all_images_accounted_for_with_no_activation(self):
        self.assertEqual(len(self.catalog.list("commands")), 99)
        self.assertEqual(len(self.catalog.list("sources")), 50)
        self.assertEqual(len(self.catalog.list("stack")), 31)
        self.assertTrue(all(x["state"] == "REFERENCE_ONLY_UNVERIFIED"
                            for x in self.catalog.list("sources")))
        self.assertTrue(all(x["state"] == "EVALUATION_ONLY"
                            for x in self.catalog.list("stack")))

    def test_all_commands_expand(self):
        for command in self.catalog.list("commands"):
            with self.subTest(command=command["command"]):
                value = self.catalog.expand(command["command"] + " Example input")
                self.assertIn(command["task"], value)
                self.assertIn("Example input", value)
                self.assertIn("advisory text only", value)

    def test_longest_match_and_word_boundary(self):
        value = self.catalog.expand("//SUMMARIZE LONG TEXT Notes")
        self.assertIn("Owner shortcut //summarize long text:", value)
        with self.assertRaises(ValueError):
            self.catalog.expand("//summarizeExtra")
        with self.assertRaises(ValueError):
            self.catalog.expand("//delete everything")
        self.assertEqual(expand_owner_prompt("  ordinary request  "), "ordinary request")

    def test_basic_catalogue_discovery_and_copy(self):
        result = self.catalog.list("sources", "earthquake geo")
        self.assertEqual(result[0]["url"], "https://earthquake.usgs.gov")
        result[0]["state"] = "ACCEPT"
        self.assertEqual(self.catalog.list("sources", "earthquake")[0]["state"],
                         "REFERENCE_ONLY_UNVERIFIED")
        self.assertEqual(self.catalog.list("stack", "grafana")[0]["scouter_id"], "grafana")

    def test_no_action_authority_in_owner_pa(self):
        mesh = FakeMesh()
        output = SigmaMitzPA(mesh).advise("//schedule A meeting tomorrow")
        self.assertFalse(output.action_executed)
        self.assertEqual(output.external_action_status, "NOT_EXECUTED")
        prompt, kwargs = mesh.calls[0]
        self.assertIn("without modifying calendars", prompt)
        self.assertEqual(kwargs["evidence"], [])
        self.assertEqual(kwargs["max_cycles"], 0)
        with self.assertRaises(ValueError):
            SigmaMitzPA(mesh).advise("//unknown")
        self.assertEqual(len(mesh.calls), 1)

    def test_wellness_commands_and_expansion_bound(self):
        for command in self.catalog.list("commands", "wellness"):
            self.assertIn("Do not provide restrictive diets", self.catalog.expand(command["command"]))
        with self.assertRaises(ValueError):
            self.catalog.expand("//research " + "x" * 2990)

    def test_natural_language_returns_links_process_and_prompts(self):
        result = self.catalog.recommend("I want to find historical maps of Zambia")
        self.assertEqual(result["state"], "LOCAL_REFERENCE_RECOMMENDATION")
        self.assertIn("geo", [item["id"] for item in result["workflows"]])
        self.assertIn("https://oldmapsonline.org", [item["url"] for item in result["links"]])
        self.assertTrue(result["workflows"][0]["process"])
        self.assertTrue(any("historical maps of Zambia" in item["prompt"]
                            for item in result["prompt_ideas"]))
        direct = self.catalog.recommend("What is nasa.gov or arxiv.org useful for?")
        self.assertTrue(any(item["url"] == "https://arxiv.org" for item in direct["links"]))
        unknown = self.catalog.recommend("Zyzzyva")
        self.assertEqual(unknown["workflows"][0]["id"], "fallback")
        self.assertFalse(unknown["links"])

    def test_existing_owner_pa_returns_database_recommendations(self):
        mesh = FakeMesh()
        output = SigmaMitzPA(mesh).advise("I want to learn astronomy")
        self.assertIn("https://eyes.nasa.gov",
                      [item["url"] for item in output.to_dict()["reference_recommendations"]["links"]])
        self.assertEqual(mesh.calls[0][0], "I want to learn astronomy")
        self.assertFalse(output.action_executed)

    def test_database_snapshot_export_and_no_overwrite(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "reference.db"
            self.catalog.export_sqlite(path)
            with sqlite3.connect(path) as db:
                self.assertEqual(db.execute("SELECT COUNT(*) FROM catalogue").fetchone()[0],
                                 sum(len(self.catalog.data[k]) for k in ("commands", "sources", "stack", "workflows", "entries"))
                                 + len(self.catalog.scouter_repositories()))
                self.assertEqual(db.execute("SELECT url FROM catalogue WHERE kind = ? AND id = ?",
                                            ("sources", "6")).fetchone()[0],
                                 "https://earthquake.usgs.gov")
            with self.assertRaises(FileExistsError):
                self.catalog.export_sqlite(path)

    def test_public_discovery_free_paid_and_platform(self):
        public = self.catalog.public_recommend("Find best AI tools and prompts for ChatGPT", "paid", "ChatGPT")
        self.assertEqual(public["state"], "PUBLIC_CATALOGUE_PREVIEW")
        self.assertTrue(any(r.get("name") == "OpenAI API" for r in public["resources"]))
        self.assertTrue(all(r["cost_model"] in {"freemium", "paid_subscription", "paid_usage", "paid_quote"}
                            for r in public["resources"]))
        self.assertTrue(any(p["platform"] == "ChatGPT" for p in public["prompts"]))
        self.assertFalse(any(p["platform"] == "Claude" for p in public["prompts"]))
        free = self.catalog.public_recommend("find tools and prompts", "free")
        self.assertTrue(any(r.get("name") == "GitHub repository search" for r in free["resources"]))
        self.assertTrue(any(r.get("name") == "Canva" for r in free["resources"]))
        self.assertFalse(any(r.get("name") == "OpenAI API" for r in free["resources"]))

    def test_unified_search_repositories_prompts_links_and_price_filters(self):
        result = self.catalog.public_search("qwen", kind="repository")
        self.assertTrue(any(r["name"] == "Qwen Code" for r in result["results"]))
        self.assertFalse(any("portfolio_fit" in r for r in result["results"]))
        prompts = self.catalog.public_search("document", kind="prompt", platform="Claude")
        self.assertTrue(any(r.get("platform") == "Claude" for r in prompts["results"]))
        paid = self.catalog.public_search("Canva", cost="paid")
        self.assertTrue(any(r.get("name") == "Canva" for r in paid["results"]))
        browse = self.catalog.public_search("", kind="repository", limit=10)
        self.assertGreaterEqual(browse["total"], 120)
        self.assertEqual(len(browse["results"]), 10)
        self.assertNotEqual(browse["results"], self.catalog.public_search("", kind="repository", limit=10, offset=10)["results"])
        held = self.catalog.public_search("GhostTrack")
        self.assertEqual(held["total"], 0)

    def test_existing_repositories_available_without_internal_fields(self):
        repos = self.catalog.list("repositories")
        self.assertGreaterEqual(len(repos), 74)
        self.assertTrue(any(r["name"] == "Supabase" for r in repos))
        for item in repos:
            self.assertNotIn("portfolio_fit", item)
            self.assertNotIn("owner_shortlist", item)
            self.assertNotIn("integration_strategy", item)
            self.assertEqual(item["state"], "REFERENCE_ONLY_UNVERIFIED")

    def test_staged_intake_is_separate_and_deduplicated(self):
        entry = {
            "kind": "link", "name": "Example public programming documentation",
            "url": "https://example.org/research", "use": "Learning",
            "how_to_use": "Read the documentation", "cost_model": "unknown",
            "pricing_url": None, "checked_on": "2026-12-22",
            "workflow_ids": ["development"], "tags": ["fixture"],
            "provenance": "Public test fixture",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.json"
            with self.assertRaises(ValueError):
                self.catalog.stage_entries([entry], path, public_only_confirmed=False)
            self.assertFalse(path.exists())
            self.assertEqual(self.catalog.stage_entries([entry], path, public_only_confirmed=True), 1)
            staged = OwnerReferenceCatalog(path)
            self.assertEqual(len(staged.entries), len(self.catalog.entries) + 1)
            self.assertEqual(staged.entries[-1]["state"], "REFERENCE_ONLY_UNVERIFIED")
            with self.assertRaises(FileExistsError):
                self.catalog.stage_entries([entry], path, public_only_confirmed=True)
            duplicate = Path(directory) / "duplicate.json"
            with self.assertRaises(ValueError):
                staged.stage_entries([{**entry, "url": "https://EXAMPLE.ORG/research/"}],
                                     duplicate, public_only_confirmed=True)
            self.assertFalse(duplicate.exists())
            secret = Path(directory) / "secret.json"
            with self.assertRaises(ValueError):
                self.catalog.stage_entries([{**entry, "url": "https://example.org/?token=secret"}],
                                           secret, public_only_confirmed=True)
            self.assertFalse(secret.exists())

    def test_repository_intake_rejects_existing_registry_entry(self):
        entry = {
            "kind": "repository", "name": "Supabase", "url": "https://github.com/SUPABASE/supabase.git",
            "use": "Database", "how_to_use": "Inspect upstream",
            "cost_model": "unknown", "pricing_url": None, "checked_on": "2026-12-22",
            "workflow_ids": ["development"], "tags": ["database"], "provenance": "Fixture",
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "candidate.json"
            with self.assertRaises(ValueError):
                self.catalog.stage_entries([entry], path, public_only_confirmed=True)
            self.assertFalse(path.exists())

    def test_catalogue_cannot_mark_a_source_as_approved(self):
        invalid = copy.deepcopy(self.catalog.data)
        invalid["sources"][0]["state"] = "ACCEPT"
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "catalog.json"
            path.write_text(json.dumps(invalid), encoding="utf-8")
            with self.assertRaises(ValueError):
                OwnerReferenceCatalog(path)


if __name__ == "__main__":
    unittest.main()
