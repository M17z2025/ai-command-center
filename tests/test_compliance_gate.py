"""Unit tests for the Sigma compliance completeness gate (not legal assurance)."""
import copy
import importlib.util
import json
import subprocess
import sys
import tempfile
from pathlib import Path
import unittest

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("compliance_gate", ROOT / "scripts" / "compliance_gate.py")
gate = importlib.util.module_from_spec(spec)
spec.loader.exec_module(gate)


def approved_record():
    data = json.loads((ROOT / "templates" / "PRODUCT_COMPLIANCE.json").read_text())
    p = data["project"]
    p.update({
        "repository": "M17z2025/example", "product_name": "Example", "legal_entity": "Example Ltd",
        "accountable_owner": "ProductOwner", "markets": ["UK"],
        "children_likely": False, "personal_data": True, "special_category_data": False,
        "financial_transactions": False, "autonomous_external_actions": False,
        "education_assessment": False, "regulated_health_purpose": False
    })
    data["ai"].update({
        "has_ai": False, "roles": [], "eu_ai_act_risk": "not_applicable",
        "systems": [], "intended_use_assessment": "No AI system involved"
    })
    data["legal"].update({
        "status": "approved", "reviewer": "LegalReviewer", "review_date": "2026-11-12",
        "sector_regulator_assessment": "Ordinary website; no identified sector regulator.",
        "jurisdiction_decisions": [{"jurisdiction":"UK","obligation":"UK GDPR","applies":True,
                                    "rationale":"Processes customer personal data"}]
    })
    for control in data["controls"].values():
        control.update(state="pass", reviewer="IndependentAssessor",
                       evidence=["https://github.com/M17z2025/example/issues/1"], rationale="")
    data["review"] = {"decision": "approved", "independent_reviewer": "IndependentReviewer",
                      "date": "2026-11-12", "release_ticket": "Release-001"}
    return data


class ComplianceGateTests(unittest.TestCase):
    def test_complete_manifest_passes_structural_gate(self):
        self.assertEqual(gate.check(approved_record()), [])

    def test_manifest_cannot_be_reused_for_another_repository(self):
        record = approved_record()
        self.assertEqual(gate.check(record, expected_repository="m17z2025/EXAMPLE"), [])
        for other in ("M17z2025/another", "another/example", "", "M17z2025/REPLACE_WITH_REPOSITORY"):
            with self.subTest(repository=other):
                self.assertTrue(any("must match" in error for error in
                                    gate.check(record, expected_repository=other)))

    def test_cli_requires_trusted_repository_and_rejects_mismatch(self):
        with tempfile.TemporaryDirectory() as tmp:
            manifest = Path(tmp) / "manifest.json"
            manifest.write_text(json.dumps(approved_record()), encoding="utf-8")
            command = [sys.executable, str(ROOT / "scripts" / "compliance_gate.py"), str(manifest)]
            missing = subprocess.run(command, capture_output=True, text=True)
            self.assertEqual(missing.returncode, 2)
            mismatch = subprocess.run(command + ["--expected-repository", "M17z2025/another"],
                                      capture_output=True, text=True)
            self.assertEqual(mismatch.returncode, 1)
            self.assertIn("must match", mismatch.stderr)
            match = subprocess.run(command + ["--expected-repository", "M17z2025/example"],
                                   capture_output=True, text=True)
            self.assertEqual(match.returncode, 0)

    def test_template_is_not_approved(self):
        original = json.loads((ROOT / "templates" / "PRODUCT_COMPLIANCE.json").read_text())
        self.assertTrue(gate.check(original))

    def test_mandatory_assurance_cannot_be_waived(self):
        for identifier in gate.MANDATORY_ASSURANCE:
            with self.subTest(control=identifier):
                record = approved_record()
                record["controls"][identifier].update(state="not_applicable", rationale="Attempted waiver")
                self.assertTrue(any(identifier + " must pass" in e for e in gate.check(record)))

    def test_missing_assurance_record_blocks(self):
        record = approved_record()
        del record["controls"]["soc2_control_assurance"]
        self.assertTrue(any("soc2_control_assurance is missing" in e for e in gate.check(record)))

    def test_missing_evidence_blocks(self):
        record = approved_record()
        record["controls"]["security_and_access"]["evidence"] = []
        self.assertTrue(any("traceable evidence" in e for e in gate.check(record)))

    def test_sector_trigger_requires_pass(self):
        record = approved_record()
        record["project"]["children_likely"] = True
        record["controls"]["children_code"]["state"] = "not_applicable"
        record["controls"]["children_code"]["rationale"] = "Incorrect"
        self.assertTrue(any("children_code must pass" in e for e in gate.check(record)))

    def test_unreviewed_ai_blocks(self):
        record = approved_record()
        record["ai"].update(has_ai=True, roles=["provider"], eu_ai_act_risk="pending_assessment",
                            systems=[{"name":"Chat","purpose":"Customer help","model_or_supplier":"Example",
                                      "human_oversight":"Human escalation", "eu_ai_act_risk":"transparency"}])
        self.assertTrue(any("pending/prohibited" in e for e in gate.check(record)))

    def test_malformed_enum_values_are_rejected_without_crashing(self):
        for field, value in (("eu_ai_act_risk", {}), ("roles", [{}])):
            with self.subTest(field=field):
                record = approved_record()
                record["ai"][field] = value
                self.assertTrue(gate.check(record))
        record = approved_record()
        record["controls"]["security_and_access"]["state"] = []
        self.assertTrue(gate.check(record))

    def test_core_security_controls_required_without_personal_data(self):
        record = approved_record()
        record["project"]["personal_data"] = False
        for identifier in ("security_and_access", "asset_and_vendor_inventory", "incident_and_recovery", "supplier_assurance"):
            with self.subTest(control=identifier):
                candidate = copy.deepcopy(record)
                candidate["controls"][identifier].update(state="not_applicable", rationale="Attempted waiver")
                self.assertTrue(any(identifier + " must pass" in error for error in gate.check(candidate)))

    def test_product_owner_cannot_self_review(self):
        record = approved_record()
        record["review"]["independent_reviewer"] = "ProductOwner"
        self.assertTrue(any("must differ" in e for e in gate.check(record)))


    def test_personal_data_controls_cannot_be_waived(self):
        for identifier in ("privacy_data_mapping", "lawful_basis_and_notices",
                           "data_subject_rights_and_retention", "security_and_access"):
            with self.subTest(control=identifier):
                record = approved_record()
                record["controls"][identifier].update(state="not_applicable", rationale="Attempted waiver")
                self.assertTrue(any(identifier + " must pass" in e for e in gate.check(record)))

    def test_ai_transparency_assessment_cannot_be_waived(self):
        record = approved_record()
        record["ai"].update(has_ai=True, roles=["deployer"], eu_ai_act_risk="transparency",
                            systems=[{"name":"Chat","purpose":"Help","model_or_supplier":"Example",
                                      "human_oversight":"Human escalation", "eu_ai_act_risk":"transparency"}])
        record["controls"]["ai_transparency_and_synthetic_media"].update(
            state="not_applicable", rationale="Attempted waiver")
        self.assertTrue(any("ai_transparency_and_synthetic_media must pass" in e
                            for e in gate.check(record)))


    def test_owner_cannot_self_review_legal_or_controls(self):
        record = approved_record()
        record["legal"]["reviewer"] = " productowner "
        self.assertIn("Legal reviewer must differ from the product owner.", gate.check(record))
        for identifier in gate.CONTROL_IDS:
            with self.subTest(control=identifier):
                record = approved_record()
                record["controls"][identifier]["reviewer"] = "PRODUCTOWNER"
                self.assertIn(f"controls.{identifier} reviewer must differ from the product owner.", gate.check(record))

    def test_reviewer_identity_normalizes_internal_whitespace(self):
        for reviewer in ("Product  Owner", " product owner ", "PRODUCT\tOWNER", "Product\u00a0Owner"):
            with self.subTest(reviewer=reviewer):
                record = approved_record()
                record["project"]["accountable_owner"] = "Product Owner"
                record["legal"]["reviewer"] = reviewer
                record["review"]["independent_reviewer"] = reviewer
                record["controls"]["security_and_access"]["reviewer"] = reviewer
                errors = gate.check(record)
                self.assertIn("Legal reviewer must differ from the product owner.", errors)
                self.assertIn("Independent reviewer must differ from the product owner.", errors)
                self.assertIn("controls.security_and_access reviewer must differ from the product owner.", errors)
        record = approved_record()
        record["project"]["accountable_owner"] = "Product Owner"
        self.assertEqual(gate.check(record), [])

    def test_schema_version_requires_integer_not_boolean_or_float(self):
        for version in (True, 1.0, "1"):
            with self.subTest(version=version):
                record = approved_record()
                record["schema_version"] = version
                self.assertTrue(any("schema_version" in e for e in gate.check(record)))


    def test_placeholder_repository_and_reviewer_block(self):
        for value in ("M17z2025/REPLACE_WITH_REPOSITORY", "M17z2025/replace_with_custom",
                      "owner/..", "repo", "https://github.com/owner/repo", " owner/repo"):
            with self.subTest(repository=value):
                record = approved_record()
                record["project"]["repository"] = value
                self.assertTrue(any("project.repository" in error for error in gate.check(record)))
        for value in (" replace_with_reviewer ", "Replace_With_Example", "UNKNOWN"):
            with self.subTest(reviewer=value):
                record = approved_record()
                record["review"]["independent_reviewer"] = value
                self.assertTrue(any("independent_reviewer" in error for error in gate.check(record)))
        record = approved_record()
        record["controls"]["security_and_access"]["evidence"] = [" replace_with_evidence "]
        self.assertTrue(any("traceable evidence" in error for error in gate.check(record)))

    def test_ambiguous_json_is_rejected(self):
        for raw in ('{"a":1,"a":2}', '{"a":{"b":1,"b":2}}',
                    '{"x":NaN}', '{"x":Infinity}', '{"x":-Infinity}'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    gate.parse_manifest(raw)
        self.assertEqual(gate.parse_manifest('{"a":{"b":1},"c":{"b":2}}'),
                         {"a":{"b":1},"c":{"b":2}})


    def test_review_dates_reject_future_and_noncanonical_values(self):
        for value in ("20261112", "2026-W01-1", "2026-02-30", "9999-12-31", "2026-11-12 ", None):
            with self.subTest(value=value):
                for section, field in (("legal", "review_date"), ("review", "date")):
                    record = approved_record()
                    record[section][field] = value
                    self.assertTrue(any(field in error for error in gate.check(record)))


    def test_each_declared_market_requires_a_valid_legal_decision(self):
        record = approved_record()
        record["project"]["markets"].append("Zambia")
        self.assertTrue(any("Declared market 'Zambia'" in e for e in gate.check(record)))
        record["legal"]["jurisdiction_decisions"].append(
            {"jurisdiction": "Zambia", "obligation": "Data protection", "applies": True, "rationale": ""})
        self.assertTrue(any("Declared market 'Zambia'" in e for e in gate.check(record)))
        record["legal"]["jurisdiction_decisions"][-1].update(
            jurisdiction=" zambia ", rationale="Synthetic test assessment")
        self.assertEqual(gate.check(record), [])


    def test_conflicting_jurisdiction_decisions_block(self):
        record = approved_record()
        record["legal"]["jurisdiction_decisions"].append(
            {"jurisdiction": " uk ", "obligation": " uk  gdpr ", "applies": False,
             "rationale": "Contradictory synthetic assessment"})
        self.assertTrue(any("conflicts with an earlier applicability decision" in e
                            for e in gate.check(record)))
        record["legal"]["jurisdiction_decisions"].reverse()
        self.assertTrue(any("conflicts with an earlier applicability decision" in e
                            for e in gate.check(record)))

    def test_separate_obligations_and_consistent_decisions_allowed(self):
        record = approved_record()
        record["legal"]["jurisdiction_decisions"].extend([
            {"jurisdiction": " UK ", "obligation": "uk gdpr", "applies": True,
             "rationale": "Consistent synthetic assessment"},
            {"jurisdiction": "UK", "obligation": "PECR", "applies": False,
             "rationale": "Separate synthetic obligation"},
            {"jurisdiction": "Zambia", "obligation": "UK GDPR", "applies": False,
             "rationale": "Separate synthetic market"},
        ])
        self.assertEqual(gate.check(record), [])

    def test_release_review_cannot_predate_legal_review(self):
        record = approved_record()
        record["review"]["date"] = "2026-11-11"
        self.assertIn("Release review must not predate the legal review.", gate.check(record))
        record["review"]["date"] = "2026-11-12"
        self.assertEqual(gate.check(record), [])



    def test_each_ai_system_requires_assessed_risk(self):
        record = approved_record()
        record["ai"].update(has_ai=True, roles=["deployer"], eu_ai_act_risk="high",
                            systems=[{"name": "Chat", "purpose": "Help", "model_or_supplier": "Example",
                                      "human_oversight": "Escalation", "eu_ai_act_risk": "high"}])
        self.assertEqual(gate.check(record), [])
        for value in (None, "", "pending_assessment", "prohibited", "not_applicable", [], {}, True):
            with self.subTest(risk=value):
                record["ai"]["systems"][0]["eu_ai_act_risk"] = value
                self.assertTrue(any("ai.systems[0].eu_ai_act_risk" in e for e in gate.check(record)))

    def test_product_risk_cannot_mask_higher_risk_ai_system(self):
        record = approved_record()
        record["ai"].update(has_ai=True, roles=["deployer"], eu_ai_act_risk="minimal",
                            systems=[{"name": "Chat", "purpose": "Help", "model_or_supplier": "Example",
                                      "human_oversight": "Escalation", "eu_ai_act_risk": "minimal"},
                                     {"name": "Assessment", "purpose": "Synthetic test", "model_or_supplier": "Example",
                                      "human_oversight": "Escalation", "eu_ai_act_risk": "high"}])
        self.assertTrue(any("ai.systems[1] risk cannot exceed" in e for e in gate.check(record)))
        record["ai"]["eu_ai_act_risk"] = "high"
        self.assertEqual(gate.check(record), [])
        record["ai"]["systems"][1]["eu_ai_act_risk"] = "prohibited"
        self.assertTrue(any("ai.systems[1].eu_ai_act_risk" in e for e in gate.check(record)))


    def test_generic_placeholders_cannot_attest_evidence_or_review(self):
        for value in ("N/A", " na ", "none", "NULL", "pending", "not  verified",
                      "not applicable", "not available", "-", "—", "TODO", "TBC",
                      "review required", "unverified", "placeholder", "missing"):
            with self.subTest(value=value):
                record = approved_record()
                record["controls"]["security_and_access"]["evidence"] = [value]
                self.assertTrue(any("traceable evidence" in e for e in gate.check(record)))
                record = approved_record()
                record["review"]["independent_reviewer"] = value
                self.assertTrue(any("independent_reviewer required" in e for e in gate.check(record)))
                record = approved_record()
                record["review"]["release_ticket"] = value
                self.assertTrue(any("release_ticket" in e for e in gate.check(record)))
        record = approved_record()
        record["controls"]["children_code"].update(
            state="not_applicable", rationale="Not applicable")
        self.assertTrue(any("children_code requires a non-applicability rationale" in e
                            for e in gate.check(record)))
        record["controls"]["children_code"]["rationale"] = (
            "Not applicable because the synthetic service is restricted to adults")
        self.assertEqual(gate.check(record), [])

    def test_special_category_scope_requires_personal_data(self):
        record = approved_record()
        record["project"].update(special_category_data=True, personal_data=False)
        self.assertIn("Special-category data is personal data; project.personal_data must be true.",
                      gate.check(record))
        record["project"]["personal_data"] = True
        self.assertEqual(gate.check(record), [])


    def test_additional_product_controls_cannot_be_ignored(self):
        identifier = "local_payment_control"
        for state in ("blocked", "not_verified", "pending", None, []):
            with self.subTest(state=state):
                record = approved_record()
                record["controls"][identifier] = {
                    "state": state, "reviewer": "IndependentAssessor",
                    "evidence": ["SyntheticEvidence-1"], "rationale": ""
                }
                self.assertTrue(any(identifier in error for error in gate.check(record)))
        record = approved_record()
        record["controls"][identifier] = None
        self.assertTrue(any(identifier in error for error in gate.check(record)))

    def test_additional_controls_require_same_evidence_and_review(self):
        record = approved_record()
        identifier = "local_payment_control"
        item = {"state": "pass", "reviewer": "IndependentAssessor",
                "evidence": ["SyntheticEvidence-1"], "rationale": ""}
        record["controls"][identifier] = item
        self.assertEqual(gate.check(record), [])
        item["evidence"] = []
        self.assertTrue(any(identifier + " needs traceable evidence" in e for e in gate.check(record)))
        item["evidence"] = ["SyntheticEvidence-1"]
        item["reviewer"] = "ProductOwner"
        self.assertTrue(any(identifier + " reviewer must differ" in e for e in gate.check(record)))
        item.update(state="not_applicable", reviewer="IndependentAssessor")
        self.assertTrue(any(identifier + " requires a non-applicability rationale" in e
                            for e in gate.check(record)))
        item["rationale"] = "Synthetic test product does not process payments"
        self.assertEqual(gate.check(record), [])
        del record["controls"]["security_and_access"]
        self.assertTrue(any("security_and_access is missing" in e for e in gate.check(record)))


    def test_unicode_identity_variants_cannot_self_approve(self):
        for owner, reviewer in (("ProductOwner", "ＰroductOwner"),
                                ("ProductOwner", "Product\u200bOwner"),
                                ("Jos\u00e9", "Jose\u0301"),
                                ("ProductOwner", "ＴＢＤ"),
                                ("Product\u202eOwner", "IndependentReviewer")):
            with self.subTest(owner=owner, reviewer=reviewer):
                record = approved_record()
                record["project"]["accountable_owner"] = owner
                record["legal"]["reviewer"] = reviewer
                record["controls"]["security_and_access"]["reviewer"] = reviewer
                record["review"]["independent_reviewer"] = reviewer
                errors = gate.check(record)
                for message in ("Legal reviewer must differ", "security_and_access reviewer must differ",
                                "Independent reviewer must differ"):
                    self.assertTrue(any(message in e for e in errors), message)
        record = approved_record()
        record["project"]["accountable_owner"] = "Jos\u00e9"
        record["legal"]["reviewer"] = "Chlo\u00e9"
        self.assertEqual(gate.check(record), [])


    def test_evidence_and_scope_reject_unicode_placeholders(self):
        for value in ("ＴＢＤ", "\u200b", "pend\u200bing", "ＲＥＰＬＡＣＥ＿ＷＩＴＨ＿ＥＶＩＤＥＮＣＥ", "\x00"):
            with self.subTest(value=value):
                record = approved_record()
                record["controls"]["security_and_access"]["evidence"] = [value]
                self.assertTrue(any("traceable evidence" in error for error in gate.check(record)))
                record = approved_record()
                record["review"]["release_ticket"] = value
                self.assertTrue(any("release_ticket" in error for error in gate.check(record)))
        record = approved_record()
        record["controls"]["security_and_access"]["evidence"] = ["Évidence-東京-1"]
        self.assertEqual(gate.check(record), [])



    def test_unicode_jurisdiction_conflicts_block(self):
        for jurisdiction, obligation in (("ＵＫ", "UK GDPR"), ("UK", "ＵＫ ＧＤＰＲ"),
                                         ("United  Kingdom", "UK GDPR"), ("Cafe\u0301", "UK GDPR")):
            with self.subTest(jurisdiction=jurisdiction, obligation=obligation):
                record = approved_record()
                first = record["legal"]["jurisdiction_decisions"][0]
                if jurisdiction.startswith("United"):
                    first["jurisdiction"] = "United Kingdom"
                    record["project"]["markets"] = ["United Kingdom"]
                elif jurisdiction.startswith("Cafe"):
                    first["jurisdiction"] = "Café"
                    record["project"]["markets"] = ["Café"]
                record["legal"]["jurisdiction_decisions"].append(
                    dict(jurisdiction=jurisdiction, obligation=obligation, applies=False,
                         rationale="Contradictory synthetic assessment"))
                self.assertTrue(any("conflicts with an earlier applicability decision" in e
                                    for e in gate.check(record)))

    def test_normalized_market_labels_match_without_changing_meaning(self):
        record = approved_record()
        record["project"]["markets"] = ["Café du Nord"]
        record["legal"]["jurisdiction_decisions"][0]["jurisdiction"] = " Cafe\u0301  du Nord "
        self.assertEqual(gate.check(record), [])
        record["project"]["markets"] = ["Different Market"]
        self.assertTrue(any("Declared market" in e for e in gate.check(record)))


if __name__ == "__main__":
    unittest.main()
