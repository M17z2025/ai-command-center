# Sigma owner reference adoption — issue #172
Date: 22 December 2026. Baseline: main at `006685a1f730c3447d10f559554320c7de10a1fe`.
Status: task-driven reference database candidate; live verification and independent sign-off outstanding.

Owner clarification: the primary deliverable is a reusable knowledge database. A normal-language request (for example, "I want to inspect historical maps and satellite imagery of Zambia") must surface relevant resource links, how to use them, an ordered process and ready-to-use command/prompt ideas. Shortcuts alone are not enough.

## Mission and evidence
The owner supplied an agentic AI stack, 99 shorthand commands and 50 research websites. The canonical control plane already has Scouter, a model-neutral mesh, private SQLite mission state, and a bounded Mitz PA role. Main has runner readiness and OpenHands fixes; PRs #167, #170 and #171 remain open at inspection. Existing Scouter has candidates for Haystack, Milvus, Grafana, Kubernetes and Moby. A candidate being accepted by Scouter is not deployment evidence.

## Specialist recommendations and alternatives
- Architecture and AI: integrate shortcuts in the existing advisory owner interface, not a parallel model/router or second assistant. Reuse current Ollama/Qwen and configured model endpoints. Prefer existing product React/Next.js, Postgres/pgvector where already provisioned, or current project data store; compare retrieval alternatives only against measured baselines.
- Research: include every supplied source as a searchable reference, but separate it from the existing strict unlimited-free software/API admission list. USGS GeoJSON is a first feed candidate, not an activated integration. NASA's API has rate limits and changing endpoints; do not assume unlimited use. Reference: https://earthquake.usgs.gov/earthquakes/feed/v1.0/geojson.php and https://api.nasa.gov/.
- Engineering alternatives: (A) add 31 new services and connectors now, rejected (duplicate resources, unverified rights/fees and unresolved worker gate); (B) use only a prompt/document list, rejected (not operationally discoverable); (C) validated local catalogue with task-to-resource workflow matching, command expansion and read-only CLI, selected as smallest reversible slice. Compare real retrieval/OCR/evaluation adapters after baseline tests.
- UX/education/wellbeing: 99 exact shortcuts grouped into nine domains; longest exact match first; unknown shortcuts fail closed; normal language continues unchanged. Creative, schedule, mail, booking, media, development and health-related requests remain advisory. Give safe balanced wellbeing guidance, age-appropriate education, no invented current evidence; use professional referrals where appropriate.
- Business/finance/operations: no new subscription, infrastructure migration or parallel datastore. Prioritise release blockers and reusable capabilities; commercial managed services are optional only after explicit budget and approved data handling. Marketing, customer support and branding commands draft, not publish.
- Security/privacy/legal: list metadata and prompts are not connector permissions or certification. Keep secrets and private prompts outside this public repository, never auto-scrape or install from references, validate rights per source/asset/model, record provenance and freshness, deny unapproved spend/action and do not send confidential data to external providers. Treat fetched content as untrusted, prevent SSRF and prompt injection in any future network adapter; preserve SOC 2/ISO 27001 evidence requirements, without implying compliance or certification.
- Independent reviewer/critic/security gatekeeper must challenge implementation and relevant trust boundaries; this document is authored by the implementation agent and is not their attestation.

## Current implementation scope
- `headquarters/scouter/owner_reference.json`: 99 commands, 50 sources, 31 distinct stack entries (repeated tools retain all depicted layer roles). Each external source is reference-only and unverified; each stack component is evaluation-only, with a reuse/pilot/managed-service approach and existing Scouter IDs when applicable.
- `sigma_runtime/owner_reference.py`: validates the local catalogue and expands command text; does not request URLs or execute actions.
- `scripts/sigma_scouter.py references {commands,sources,stack} --query ...`: searches the catalogue.
- `sigma_runtime/owner_pa.py`: recognised shortcuts work through the existing advisory mesh; no new service, ports, persistence, credentials or side-effect permissions. Unknown shortcuts reject without invoking the model.
- `tests/test_sigma_owner_reference.py`: coverage, matching, lookup, bounds, wellbeing instruction, no action result, fail-closed source state.
- Built-in assistant commands are Sigma-specific, not assumed native ChatGPT commands. Actual image creation, live research, booking, scheduling and sending require the relevant commissioned connector; the expansion itself does not perform those actions.

## Natural-language knowledge database
The JSON catalogue is the reviewable persistent source of truth, not a second
service. It is extensible: add sequenced records and link sources to workflows
in a reviewable PR. The 13 workflow families cover all 50 original sources.
Stack entries include candidate upstream URLs where identifiable; Promptly
remains identity-required. Source and upstream URLs do not prove access rights.

```bash
python scripts/sigma_scouter.py recommend "I want to inspect historical maps and satellite imagery of Zambia"
python scripts/sigma_scouter.py recommend "I want to build a document OCR and retrieval system"
python scripts/sigma_scouter.py export-references --db /tmp/sigma-reference-new.sqlite
```

The recommendation result includes matching workflow IDs and keywords, an
ordered process per workflow, all associated source URLs with their intended
uses, stack candidates with intended integration approaches and URLs, prompt
ideas with the task inserted, and evidence limitations. Unknown intents yield
a research/clarification process, not invented relevant links. Normal Owner PA
requests also return this structured recommendation alongside the advisory
mesh output; it does not change the model input or authority. The offline
Scouter lookup does not require a live model, API key or network. The SQLite
export is a portable public-metadata snapshot: it does not contain user tasks,
and fails if its destination already exists. There is no silent mutation of
the existing private mission database or separate server.

The first matcher is deterministic keywords/phrases and exact domain names,
not universal semantic retrieval. Multi-domain tasks return the union and
display the matched terms. Future evaluation should compare recall and
precision against realistic tasks, then add local semantic matching inside
existing infrastructure if justified; do not claim every arbitrary request is
correctly understood. New source activation still requires verification.

## Ordered rollout and acceptance
| Priority | Work | Acceptance |
|---|---|---|
| P0 | Review existing runner PRs #167/#170/#171, prove existing private runner and current model-backed owner mission; avoid new services | Exact-head CI, independent gates, real task evidence; no duplicate runner |
| P1 | Reference catalogue and command routing (this PR) | All entries counted, local and repository tests green; normal language unchanged, no authority increase |
| P1 | Document pipeline: baseline existing extraction then compare Apache Tika, spaCy, Hugging Face and existing Scouter Docling/Unstract | Representative public/synthetic documents, page provenance, quality/latency benchmark, sandbox, licence/security review |
| P1 | Search/retrieval: benchmark minimal current store against Haystack, LangChain, LlamaIndex and FAISS; Milvus only for demonstrated scaling | Citation fidelity, retrieval recall, data isolation and backup/recovery demonstrated |
| P1 | Observability: instrument existing runner with OpenTelemetry and use existing approved Grafana/Prometheus-compatible backend if present | Traces, metrics, error/latency and task completion correlation, no raw sensitive prompts; https://opentelemetry.io/docs/what-is-opentelemetry/ |
| P2 | Research adapters: verify API/data terms/quotas and provenance, then test USGS, World Bank, NASA, OSM and other official sources by domain | Explicit rights and quotas, bounded network reads of public data, timestamps, caching, attribution, synthetic and authorised live tests |
| P2 | Model and prompt evaluation: compare configured Qwen/Ollama baseline with approved models/tools, DSPy, Promptly if exact upstream identified | Task-based quality/cost/latency benchmark, no automatic paid fallback |
| P3 | Managed options (Azure/Fabric/Cohere etc.), alternate UI/hosting, Kubernetes | Only if current infrastructure cannot meet measured needs; owner spend/secret gate plus approved migration/rollback |

Source-specific follow-ups: public data is not automatically free for commercial redistribution; maps, photography, artwork, flight/ship data, music and archives may need asset-level permission. Browser references are for research/navigation, not copied content. Research outputs must distinguish primary sources from secondary commentary/preprints. No external queries run on behalf of users by this change.

## Verification and rollout
Targeted local verification in an isolated temporary fixture using exact GitHub-fetched owner PA/Scouter sources and new code: 18 tests passed (10 new, 8 existing), CLI source lookup returned USGS and a natural-language historical-map/satellite task returned 23 links, 8 stack candidates and 6 prompt ideas; SQLite exported 193 records (99 commands, 50 sources, 31 stack entries and 13 workflows). Full repository CI has not yet been verified on the new PR head; the local fixture deliberately does not replace whole-repository CI. No model-backed, live connector, private host, production deployment or independent assurance is claimed.
Rollback: revert this change; no migration or persistent state change. Move to commissioning only after exact-head CI, independent review and existing private-host model-backed smoke. Record each activation with version, evidence, licence/terms, test, deployment and rollback in its own issue/PR. Keep #172 open until the intended rollout is evidenced.

## Owner expansion — ongoing single public wiki/search engine
The owner explicitly wants one useful public product combining AI tools (free/paid), GitHub repositories including historical lists, model-specific prompts, website links and task processes. Reuse the existing reference database and Scouter rather than start a new duplicated data store. Public responses are a separate allowlisted projection and must not expose internal portfolio/trust/operational metadata. The public search preview is keyword-ranked, not a universal semantic engine, quality leaderboard, or live web search. The project name/URL, publication approval and public frontend are not yet selected or commissioned.

Coverage in the current source candidate: 355 searchable records. 131 external repository references, 69 links, 110 prompt records, 31 AI stack entries, 14 workflows. Source dates/provenance are explicit; public cost model distinguishes free reference, self-hosted open source, freemium, paid usage/subscription/quote, unknown. Free reference does not mean unlimited API/service usage, and free prompts can require paid models. Original prompts cover ChatGPT, Claude, Gemini, Qwen, Copilot, Perplexity, Grok, DeepSeek, Mistral and cross-platform use. 67 prior external references recovered from a historical audit, 15 already in Scouter, 38 newly retained as public candidates, 14 held pending review. Additional 19 repositories from historical links, ledger and current upstream prompt-source discovery. No historical private product repos exported from the audit. This is not complete evidence of every historical chat.

### Discovery and quality gate
- Primary discovery: GitHub repository search, official MCP Registry, Hugging Face Hub, PyPI, npm, official model/vendor guides, Docker trusted content, public data/academic repositories already in the catalogue; competitor directories are leads only. No bulk copying protected descriptions or paid prompts. Prompt libraries with explicit licences may be selectively curated only after verifying provenance, safety and compatibility; prefer original templates.
- Verify on official upstream: intended capability, actual maintenance/releases, licence and commercial rights including dependencies/models/data, security (OSV, OpenSSF Scorecard and scoped independent review), pricing/limits and local compute costs, portability, ease of use, test evidence, disclosure of affiliate/sponsored content.
- Rank per user objective by usefulness and evidence, not stars alone. Proposed ranking rubric: task fit 30; reproducible outcome 25; reliability and maintenance 15; cost/value 15; usability/portability 10; documentation 5. Security, rights and privacy are hard gates, not outweighed by score. Unknown evidence must be explicitly marked; no rankings labelled verified without evaluation. Current search scores lexical relevance only, not this quality rubric.
- Ongoing intake: user or Scouter submits public-only metadata to a staged candidate. Normalise/dedupe against canonical Scouter and reference catalogue, review evidence, then merge reviewed updates. Keep hold/archive refs outside public discovery. Never automatically activate paid products, publish private submissions, execute retrieved prompt text, fetch arbitrary URLs from user input, install code or make external changes.
- User-facing roadmap: single accessible search interface and browse categories, goal wizard, free/paid and model filters, detail pages with sources and reviewed-on date, comparable alternatives and copyable prompts; separate moderated submissions/report-a-link workflow, privacy protections, rate limits, abuse mitigation, accessibility, benchmarked ranking and independent security/user acceptance. Avoid copying competitor layouts, proprietary text or paid prompts.

### Evidence
23 targeted offline tests passed, including public search pagination/filtering, cost classification, platform selection, private-field exclusions, staged intake/duplicate rejection and historical hold exclusion. Whole-repository exact-head CI and independent release review remain pending at source-change time. Actual public web UI, moderation backend, hosted service, ranking quality evaluation and source-by-source rights/price checks are outstanding. Use this catalogue as reference guidance, not an installation list or a certification claim.

## Knowledge discovery and editorial guides — owner approval 22 December 2026

### Design / acceptance
- Accountable route: existing Sigma Scouter (Research & Evidence Director) with Sigma engineering planning, security, and independent review gates. Verified evidence: four public GitHub searches, 30 returned rows each before deduplication; selected public upstream documentation reviewed. Continue omitted because the upstream README states maintenance has ceased. No claim of popularity or quality rank simply because a search returned a project.
- Compared arbitrary crawling, copying an existing directory and bounded source APIs plus original editorial review. Select the last: minimal metadata, explicit rights, limited network surface, no raw third-party page text/prompt ingestion, no purchase/install, canonical existing catalogue unchanged by the collector. Manual/held source registry includes Futurepedia, Future Tools, TAAFT, AlternativeTo, OpenAlternative, Product Hunt and prompts.chat until appropriate permissions/data policies and content-level review are established. GitHub and Hugging Face public metadata API docs: https://docs.github.com/en/rest/search/search and https://huggingface.co/docs/hub/api. Public data is not automatically licensed for bulk reuse.
- Acceptance: no credentials, private repositories, arbitrary URL retrieval, redirects, untrusted instructions, duplicate pending rows, silent partial-success reporting or automatic promotion. Fixed APIs, two rotating GitHub topics (up to 30 per query) and one HF model query (up to 30); max 4 MiB/response, bounded timeouts, quota failure stops run, 10,000 pending cap and local file lock/atomic replace. Unknown/gated/private identities fail conservative checks; no provider calls are executed from public user input. Queued identities require editorial and rights review. Use existing stage-intake with reviewed entry batches (max 50), exact-head independent security/quality CI gates and reviewed PR. Licence/cost/security ranking remains unresolved until individually evidenced. Model and API kinds are supported for reviewed entries; collector metadata never implies approval or free use.
- Nineteen additions: 16 public GitHub repositories, 3 directory/API references, each with original non-execution-verified detail guide. Other cards return a clearly labelled template; missing facts remain unknown, not fabricated. Cost remains unknown for many entries until current official plans and licence reviewed. Detail command does not fetch or execute resources. Current 374 searchable records, from 355. Source-date field is not proof of continuing availability. Public UI, substantive price comparisons, individual resource tests, historical full-year recovery, moderated submission service and actual full-directory crawling remain outstanding.

### Existing approved Linux/VPS commissioning (no new server)
After exact-head CI and independent security review, run using the reviewed checkout, a dedicated unprivileged account/private mode-0700 directory and existing scheduler. No root or GitHub write credential required. Do NOT use the private Sigma mission DB or expose the review queue publicly. Run once manually first:

```sh
python scripts/sigma_scouter.py discovery-sources
python scripts/sigma_scouter.py public-detail Firecrawl
python scripts/sigma_scouter.py discover-public --source all --queue /path/to/private/discovery.review-queue.json --confirm-public-only
````

Use the existing VPS scheduler to invoke this exact command once daily (08:30 Europe/London) with a bounded job timeout and non-overlapping lease. Monitor exit status and last_run, net-new and pending count; errors/partial results exit nonzero, queue survives restart and no pending entry becomes public. Keep the queue and lock files outside Git and restrict file permissions; stop schedule on persistent 403/429 or source terms changes; do not circumvent. No paid subscriptions or credentials required for the implemented requests. Retention: resolve pending entries regularly; review queue max 10,000; archive only reviewed non-sensitive evidence under existing governance. Revert PR to rollback code; stop the single schedule and preserve queue for review, no production data migration. Do not overwrite or duplicate existing deployment or pause other scheduled jobs.

### Evidence and next action
29 targeted offline tests on isolated fixture: 6 new discovery/guide tests and 23 existing. Direct API smoke failed in restricted coding environment; run the exact source candidate on the approved VPS in isolated staging, capture status and counts, then request mandatory independent review. Source-level readiness is not public deployment or compliance certification. CI and independent review pending at commit time; preserve issue #172 and draft #173. Next: isolated VPS API smoke, then approved schedule commissioning, public web interface on safe projection, editorial price/licence review, and independent browser acceptance. Do not auto-publish or auto-install discovered candidates.


## Public-facing knowledge preview and community moderation — owner approved 22 December 2026

### Product/engineering decision and acceptance
One maintained knowledge catalogue remains the source of truth. The user-facing preview renders only the existing allowlisted public projection (currently 374 records); no separate copied canonical catalogue, external inference, external analytics, private product metadata, project repository access, or request-driven crawling. Considered a separate hosted directory/marketplace versus extending Scouter with an exported, browser-local read interface and a private moderation queue. Selected the latter for fidelity, low initial operating cost, privacy and incremental rollout. Community transaction storage is NOT a second knowledge catalogue: it holds only pending and reviewed contributions. Its approved submissions are intake leads; an editor must independently review rights, security, pricing and usage, then use the existing stage-intake and reviewed PR path. Do not auto-publish.

Community actions: public-only source/name/category/short reason submission; one moderated rating per anonymous browser marker and resource (not proof of unique human identity); enumerated reports (broken/outdated/incorrect/price/security/unsafe/duplicate); editor approval/rejection/resolution on private CLI; approved rating aggregates only, reviewed report flags, separate source-check evidence/date. No public reviewer/admin endpoint; no personal accounts, email, raw IP capture by application logging, anonymous search storage, raw scraped prompts, purchases or tool execution. Anonymous browser markers are pseudonymous, not proof of anonymity or identity. The preview uses host/origin restrictions, loopback-only bind, HttpOnly SameSite cookie, bounded JSON, SQL parameters, separate private mode-0700 directory and 0600 application-ID-checked SQLite file, unique constraints, per-browser/day and queue caps, atomic transactions and CSP. The server is a staging implementation, not production hardening. The offline HTML uses the same template/data; submissions only store demo data in the user's browser, clearly labelled and clearable. It cannot forward feedback. Search is local lexical/goal workflow lookup; not semantic AI or quality ranking. Community popularity is not source/adoption verification; a source-check note is not safety, pricing or successful-installation certification.

### Commands
```sh
# owner-only standalone review; does not publish or connect to a server
python -m sigma_runtime.knowledge_web export-preview --output /path/to/Sigma_Knowledge_Preview.html
# isolated staging only; use a new private directory and non-conflicting loopback port
install -d -m 0700 /path/to/private-community
python -m sigma_runtime.knowledge_web serve --db /path/to/private-community/community.db --port 0
# private host moderator commands (not accessible to website visitors)
python -m sigma_runtime.knowledge_web moderation-list --db /path/to/private-community/community.db --status pending
python -m sigma_runtime.knowledge_web moderate --db /path/to/private-community/community.db --id <id> --decision approve
python -m sigma_runtime.knowledge_web verify-source --db /path/to/private-community/community.db --target <resource-key> --evidence <public-source-url> --confirm-source-reviewed
python -m sigma_runtime.knowledge_web purge-expired --db /path/to/private-community/community.db --days 90 --confirm
```

Moderation approval of submissions never adds a resource to search. Use moderation-list --status approved as editorial intake, inspect official sources and fill the existing entries schema; then stage-intake and normal reviewed PR. Resolve when the editorial action is complete. For approved reports, resolve when reviewed correction is complete. Do not duplicate or expose the existing private discovery queue. No source or verification URL is automatically visited. Retention purge affects old pending, rejected or resolved feedback; approved votes and source checks remain until a reviewed retention/deletion design is implemented. Never purge the canonical catalogue or private mission store.

### Hosting recommendation (not provisioned)
Staging: exact reviewed branch on existing approved VPS, isolated test checkout, dedicated unprivileged identity and random loopback port, no firewall/DNS changes. User can open downloadable standalone preview without installing anything. For production, proposed `knowledge.mi7z.com` (owner to confirm DNS/domain; not registered or pointed). Separate public-facing isolated service behind HTTPS reverse proxy/CDN, non-root user, restricted egress, no access to Sigma mission DB, Git credentials, internal services, review queue or other products. Keep canonical read-only public snapshot separate from private feedback transaction storage; production moderator access via protected owner authentication/MFA or existing private operator boundary. Implement explicit approved public origin, Secure cookies, service supervision, TLS, abuse protection, request/concurrency limits, hardened production app server, backups/restore tests, data-rights/retention/notice, accessible design and monitoring; do not expose this loopback preview directly. Existing VPS free space must be measured before commissioning; separate isolated hosting if resource/security checks fail. No spend/domain activation/new infrastructure authorized by this source candidate. Rollback: stop isolated preview, preserve queue for authorized review; revert source PR. No other workloads changed.

### Verification / release gates
38 targeted isolated unit/HTTP tests passed (nine new community tests plus earlier 29); includes moderation state transitions, duplicate and concurrent votes, data boundaries, private path permissions, rejected credential/query URLs, wrong DB identity, retention, bounded requests, CSRF/host rejection, admin route absent, public aggregate nonpublication. Browser QA script uses a fresh synthetic-only local staging DB, verifies desktop/mobile main journey and captures screenshots; independent end-user tester and security review required prior to public release. Full exact-head CI, live VPS staging browser evidence, actual account/MFA abuse controls, production origin/TLS, independent review, legal/rights and retention policy, and domain decision remain required. Daily discovery also remains unscheduled: two real prior API runs produced 102 unique pending leads, separate from 374 catalogue records. Do not treat 102 as approved or publish site automatically.
