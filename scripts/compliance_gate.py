#!/usr/bin/env python3
"""Fail-closed structural/evidence gate for Sigma product compliance manifests.

Validates required records and reviewer attestations, NOT legal truth or
underlying evidence. Independent manual assurance remains mandatory.
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import pathlib
import re
import sys
import unicodedata

CONTROL_IDS = (
    "asset_and_vendor_inventory",
    "privacy_data_mapping",
    "lawful_basis_and_notices",
    "data_subject_rights_and_retention",
    "security_and_access",
    "incident_and_recovery",
    "ai_governance_and_testing",
    "ai_transparency_and_synthetic_media",
    "supplier_assurance",
    "accessibility_and_consumer_rights",
    "children_code",
    "special_category_data",
    "financial_regulatory_scoping",
    "agent_action_governance",
    "education_high_risk_scoping",
    "medical_device_scoping",
    "soc2_control_assurance",
    "iso27001_isms_assurance",
    "release_change_management",
    "security_risk_management",
    "business_continuity_assurance",
)
MANDATORY_ASSURANCE = (
    "soc2_control_assurance", "iso27001_isms_assurance", "release_change_management",
    "security_risk_management", "business_continuity_assurance", "security_and_access",
    "asset_and_vendor_inventory", "incident_and_recovery", "supplier_assurance",
)

FLAGS = (
    "children_likely", "personal_data", "special_category_data",
    "financial_transactions", "autonomous_external_actions",
    "education_assessment", "regulated_health_purpose",
)
TRIGGERED = {
    "children_likely": "children_code",
    "special_category_data": "special_category_data",
    "financial_transactions": "financial_regulatory_scoping",
    "autonomous_external_actions": "agent_action_governance",
    "education_assessment": "education_high_risk_scoping",
    "regulated_health_purpose": "medical_device_scoping",
}
RISK = {"not_applicable", "minimal", "transparency", "high", "pending_assessment", "prohibited"}
ROLES = {"provider", "deployer", "importer", "distributor", "product_manufacturer"}
EMPTY = {
    "", "TBD", "UNKNOWN", "REVIEW_REQUIRED", "REPLACE_WITH_PRODUCT", "REPLACE_WITH_REPOSITORY",
    "N/A", "NA", "NONE", "NULL", "PENDING", "NOT VERIFIED", "NOT APPLICABLE",
    "NOT AVAILABLE", "-", "—", "TODO", "TBC", "REVIEW REQUIRED", "UNVERIFIED",
    "PLACEHOLDER", "MISSING",
}


def meaningful(value: object) -> bool:
    if not isinstance(value, str):
        return False
    canonical = unicodedata.normalize("NFKC", value)
    if any(unicodedata.category(c).startswith("C") and not c.isspace() for c in canonical):
        return False
    normalized = " ".join(canonical.split()).upper()
    return normalized not in EMPTY and not normalized.startswith("REPLACE_WITH_")


def repository_valid(value: object) -> bool:
    return (isinstance(value, str)
            and re.fullmatch(r"[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+", value) is not None
            and all(meaningful(part) and part not in {".", ".."} for part in value.split("/")))


def repository_matches(value, expected):
    return (repository_valid(value) and repository_valid(expected)
            and value.casefold() == expected.casefold())


def reject_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("Duplicate JSON object key")
        result[key] = value
    return result


def reject_nonfinite_constant(value):
    raise ValueError("Non-finite JSON constant")


def parse_manifest(raw: str):
    return json.loads(raw, object_pairs_hook=reject_duplicate_keys,
                      parse_constant=reject_nonfinite_constant)


def identity_key(value: object) -> str | None:
    if not isinstance(value, str):
        return None
    normalized = unicodedata.normalize("NFKC", value)
    # Reject invisible formatting/control characters in attested identities.
    if any(unicodedata.category(c).startswith("C") and not c.isspace()
           for c in normalized):
        return None
    if not meaningful(normalized):
        return None
    return " ".join(normalized.split()).casefold()


def independent_of_owner(owner: object, reviewer: object) -> bool:
    owner_key, reviewer_key = identity_key(owner), identity_key(reviewer)
    return owner_key is not None and reviewer_key is not None and owner_key != reviewer_key


def date_valid(value: object) -> bool:
    if not isinstance(value, str) or re.fullmatch(r"[0-9]{4}-[0-9]{2}-[0-9]{2}", value) is None:
        return False
    try:
        return dt.date.fromisoformat(value) <= dt.date.today()
    except ValueError:
        return False


def system_risk_errors(system, product_risk, index):
    if not isinstance(system, dict):
        return []  # existing shape check rejects non-objects
    risk = system.get('eu_ai_act_risk')
    ranks = {'minimal': 0, 'transparency': 1, 'high': 2}
    if not isinstance(risk, str) or risk not in ranks:
        return [f'ai.systems[{index}].eu_ai_act_risk must be assessed and cannot be pending/prohibited.']
    if isinstance(product_risk, str) and product_risk in ranks and ranks[product_risk] < ranks[risk]:
        return [f'ai.systems[{index}] risk cannot exceed the declared product risk.']
    return []


def check(record: object, *, expected_repository: str | None = None) -> list[str]:
    errors: list[str] = []

    def require(condition: bool, description: str) -> None:
        if not condition:
            errors.append(description)

    if not isinstance(record, dict):
        return ["Manifest must be a JSON object."]
    require(type(record.get("schema_version")) is int and record["schema_version"] == 1,
            "schema_version must equal integer 1.")
    project = record.get("project")
    if not isinstance(project, dict):
        return errors + ["Missing project object."]
    require(repository_valid(project.get("repository")),
            "project.repository must be a non-placeholder owner/repository identifier.")
    if expected_repository is not None:
        require(repository_matches(project.get("repository"), expected_repository),
                "Manifest repository must match the independently supplied release repository.")
    for key in ("product_name", "legal_entity", "accountable_owner"):
        require(meaningful(project.get(key)), f"project.{key} is required.")
    markets = project.get("markets")
    require(isinstance(markets, list) and bool(markets) and all(meaningful(m) for m in markets),
            "project.markets must list the in-scope countries/markets.")
    for flag in FLAGS:
        require(type(project.get(flag)) is bool, f"project.{flag} requires a true/false decision.")

    require(project.get("special_category_data") is not True or project.get("personal_data") is True,
            "Special-category data is personal data; project.personal_data must be true.")

    ai = record.get("ai")
    if not isinstance(ai, dict):
        return errors + ["Missing ai object."]
    has_ai = ai.get("has_ai")
    require(type(has_ai) is bool, "ai.has_ai requires a true/false decision.")
    risk = ai.get("eu_ai_act_risk")
    require(isinstance(risk, str) and risk in RISK, "ai.eu_ai_act_risk is invalid.")
    require(isinstance(risk, str) and risk not in {"pending_assessment", "prohibited"},
            "AI Act risk is pending/prohibited; release must remain blocked.")
    roles = ai.get("roles")
    require(isinstance(roles, list) and all(isinstance(role, str) and role in ROLES for role in roles),
            "ai.roles must be a list of valid EU AI Act roles.")
    systems = ai.get("systems")
    require(isinstance(systems, list), "ai.systems must be a list.")
    require(meaningful(ai.get("intended_use_assessment")), "ai.intended_use_assessment is required.")
    if has_ai is True:
        require(bool(roles), "AI products must identify provider/deployer/etc role.")
        require(bool(systems), "AI products must inventory their AI systems.")
        require(risk != "not_applicable", "AI products require a reasoned EU AI Act classification.")
        if isinstance(systems, list):
            for index, system in enumerate(systems):
                require(isinstance(system, dict) and
                        all(meaningful(system.get(k)) for k in ("name", "purpose", "model_or_supplier", "human_oversight")),
                        f"ai.systems[{index}] requires name, purpose, model_or_supplier and human_oversight.")
                errors.extend(system_risk_errors(system, risk, index))
    elif has_ai is False:
        require(risk == "not_applicable", "Non-AI products should record risk not_applicable.")
        require(roles == [] and systems == [], "Non-AI products should not list AI roles/systems.")

    legal = record.get("legal")
    if not isinstance(legal, dict):
        return errors + ["Missing legal object."]
    require(legal.get("status") == "approved", "legal.status must be approved after independent review.")
    require(meaningful(legal.get("reviewer")), "legal.reviewer is required.")
    require(independent_of_owner(project.get("accountable_owner"), legal.get("reviewer")),
            "Legal reviewer must differ from the product owner.")
    require(date_valid(legal.get("review_date")), "legal.review_date must be ISO YYYY-MM-DD.")
    require(meaningful(legal.get("sector_regulator_assessment")), "legal.sector_regulator_assessment is required.")
    decisions = legal.get("jurisdiction_decisions")
    require(isinstance(decisions, list) and bool(decisions), "legal.jurisdiction_decisions must document applicable laws and exclusions.")
    assessed_markets = set()
    assessed_obligations = {}
    if isinstance(decisions, list):
        for i, decision in enumerate(decisions):
            valid = (isinstance(decision, dict) and
                     meaningful(decision.get("jurisdiction")) and meaningful(decision.get("obligation")) and
                     type(decision.get("applies")) is bool and meaningful(decision.get("rationale")))
            require(valid, f"legal.jurisdiction_decisions[{i}] needs jurisdiction, obligation, applies and rationale.")
            if valid:
                jurisdiction = decision["jurisdiction"].strip().casefold()
                obligation = " ".join(decision["obligation"].split()).casefold()
                key = (jurisdiction, obligation)
                applies = decision["applies"]
                require(key not in assessed_obligations or assessed_obligations[key] == applies,
                        f"legal.jurisdiction_decisions[{i}] conflicts with an earlier applicability decision.")
                assessed_obligations[key] = applies
                assessed_markets.add(jurisdiction)
    if isinstance(markets, list):
        for market in markets:
            if meaningful(market):
                require(market.strip().casefold() in assessed_markets,
                        f"Declared market {market!r} requires a valid legal jurisdiction decision using the same market label.")

    controls = record.get("controls")
    if not isinstance(controls, dict):
        return errors + ["Missing controls object."]
    # Validate declared product/jurisdiction-specific controls as well as the baseline.
    # A blocked additional control must never be silently ignored.
    for identifier in dict.fromkeys((*CONTROL_IDS, *controls)):
        item = controls.get(identifier)
        if not isinstance(item, dict):
            errors.append(f"controls.{identifier} is missing.")
            continue
        state = item.get("state")
        require(isinstance(state, str) and state in {"pass", "not_applicable"},
                f"controls.{identifier} is {state!r}, expected independently reviewed pass/not_applicable.")
        require(meaningful(item.get("reviewer")), f"controls.{identifier} requires reviewer.")
        require(independent_of_owner(project.get("accountable_owner"), item.get("reviewer")),
                f"controls.{identifier} reviewer must differ from the product owner.")
        if state == "pass":
            ev = item.get("evidence")
            require(isinstance(ev, list) and bool(ev) and all(meaningful(e) for e in ev),
                    f"controls.{identifier} needs traceable evidence references.")
        if state == "not_applicable":
            require(meaningful(item.get("rationale")),
                    f"controls.{identifier} requires a non-applicability rationale.")
    for identifier in MANDATORY_ASSURANCE:
        if isinstance(controls.get(identifier), dict):
            require(controls[identifier].get("state") == "pass",
                    f"controls.{identifier} must pass for every active product; inherited controls require evidence.")
    for flag, identifier in TRIGGERED.items():
        if project.get(flag) is True and isinstance(controls.get(identifier), dict):
            require(controls[identifier].get("state") == "pass",
                    f"controls.{identifier} must pass because project.{flag} is true.")
    if project.get("personal_data") is True or project.get("special_category_data") is True or project.get("children_likely") is True:
        for identifier in ("privacy_data_mapping", "lawful_basis_and_notices", "data_subject_rights_and_retention", "security_and_access"):
            if isinstance(controls.get(identifier), dict):
                require(controls[identifier].get("state") == "pass",
                        f"controls.{identifier} must pass for products processing personal data.")
    if has_ai is True:
        for identifier in ("ai_governance_and_testing", "ai_transparency_and_synthetic_media"):
            if isinstance(controls.get(identifier), dict):
                require(controls[identifier].get("state") == "pass",
                        f"controls.{identifier} must pass for an AI product.")

    review = record.get("review")
    if not isinstance(review, dict):
        return errors + ["Missing review object."]
    require(review.get("decision") == "approved", "review.decision must be approved.")
    require(meaningful(review.get("independent_reviewer")), "review.independent_reviewer required.")
    require(date_valid(review.get("date")), "review.date must be ISO YYYY-MM-DD.")
    if date_valid(review.get("date")) and date_valid(legal.get("review_date")):
        require(review["date"] >= legal["review_date"],
                "Release review must not predate the legal review.")
    require(meaningful(review.get("release_ticket")), "review.release_ticket must identify a real release review.")
    require(independent_of_owner(project.get("accountable_owner"), review.get("independent_reviewer")),
            "Independent reviewer must differ from the product owner.")
    return errors


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=pathlib.Path, help="Path to compliance/PRODUCT_COMPLIANCE.json")
    parser.add_argument("--expected-repository", required=True,
                        help="Trusted release repository (owner/name), supplied by CI, not by the manifest")
    args = parser.parse_args()
    if not repository_valid(args.expected_repository):
        parser.error("--expected-repository must be a non-placeholder owner/repository identifier")
    try:
        record = parse_manifest(args.manifest.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, ValueError) as exc:
        print(f"BLOCKED: could not read valid manifest: {exc}", file=sys.stderr)
        return 2
    errors = check(record, expected_repository=args.expected_repository)
    if errors:
        print(f"BLOCKED: {len(errors)} unresolved compliance record issue(s):", file=sys.stderr)
        for error in errors:
            print(f" - {error}", file=sys.stderr)
        return 1
    print("PASS: manifest structure/evidence references/review attestations recorded.")
    print("NOT A LEGAL CERTIFICATION: verify real evidence and independent approval before release.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
