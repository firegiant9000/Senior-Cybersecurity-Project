# Data Source Status

Authoritative list of every dashboard dataset and its current backing. The
frontend renders a `real | static | mocked | pending` badge on each widget
that pulls from this registry. The single source of truth is
[backend/app/services/data_status.py](../backend/app/services/data_status.py)
(exposed at `GET /api/v1/data-status`). This document mirrors that registry
for human review and audit purposes.

> **Update rule:** edit the Python registry first; this doc reflects it.
> If they drift, the registry wins — file a PR to re-sync the doc.

---

## Status meanings

| Status    | Meaning                                                                  |
|-----------|--------------------------------------------------------------------------|
| `real`    | Live data refreshed from the upstream source on a scheduled cadence.    |
| `static`  | Curated snapshot. Updates only when the source itself releases new data.|
| `mocked`  | Placeholder values. Not real data. Should not be used for decisions.    |
| `pending` | Feature is wired up but no data has been ingested yet.                  |

---

## Registry

| Dataset key                  | Widget / surface                          | Status   | Source                                                                |
|------------------------------|-------------------------------------------|----------|-----------------------------------------------------------------------|
| `nvd_cves`                   | NVD table; Vulnerabilities summary strip | real     | NIST National Vulnerability Database (scheduled ingest)              |
| `kev`                        | KEV table; Threat Overview; Emerging Threats | real     | CISA KEV catalog (scheduled ingest)                                  |
| `epss`                       | Exploitability column in NVD table       | real     | FIRST.org EPSS API — daily scheduled ingest                          |
| `ic3_incidents`              | IC3 incident list; Incident landscape tables and charts | static   | FBI IC3 2023 annual report (static summary)                          |
| `ic3_geographic`             | Cyber Crime Map (Incident Trends)        | static   | FBI IC3 2023 annual report (static summary)                          |
| `ic3_sector_attack_matrix`   | Sector × Attack heatmap (Incident Trends) | static   | FBI IC3 2023 annual report (static summary)                          |
| `ic3_temporal_trends`        | YoY trend lines                          | static   | FBI IC3 annual reports (multi-year static)                           |
| `bea_economics`              | Economic indicators tab                  | real     | U.S. Bureau of Economic Analysis API                                 |
| `executive_summary`          | Printable executive report               | real     | Derived from org profile + NVD/KEV/IC3 aggregates                    |
| `risk_score`                 | Vulnerabilities summary strip; Threat Overview | real     | Derived from CVSS + KEV signals                                      |
| `vendor_alerts`              | Vendor Alerts card                       | real     | KEV matches against the org's declared vendor stack                  |
| `loss_projection`            | Projected Annual Loss card               | static   | Statistical model over IC3 sector benchmarks                         |
| `org_risk_score`             | SMB Advisor: Org Risk Score card         | static   | Org profile scored against static IC3 sector weights and size factors |
| `ai_summary`                 | AI Summary tab                           | real     | LLM-generated summary over current dashboard signals                 |
| `domain_checks`              | Findings: sources used in this scan      | pending  | HIBP / Shodan / OTX / crt.sh, on demand; keyless sources skipped     |
| `anomalies_ic3`              | Anomalies: IC3 State Anomalies           | static   | Statistical z-score over IC3 static dataset                          |
| `anomalies_vendors`          | Vendor anomaly tab                       | real     | Derived from live KEV / NVD signals                                  |
| `assets_inventory`           | Assets tab, Inventory Health card        | real     | User-uploaded CSV + scanner agent check-ins (M365 sync behind flag)  |
| `asset_software`             | Per-asset software list, drill-down      | real     | Derived from uploaded inventory and scanner agent check-ins          |
| `scan_runs`                  | Upload history / "last upload" badge     | real     | One row per CSV upload / M365 sync / agent check-in                  |
| `asset_kev_matches`          | Asset → CVE drill-down, KEV badges       | real     | Literal vendor+product match — preliminary until Month 3 CPE matcher |
| `vendor_aliases`             | Matcher dictionary (Month 3 input)       | static   | Hand-curated alias → canonical map (Phase A5 seed)                   |

---

## Demo mode (per-organisation)

`ENABLE_DEMO_MODE` (a global config flag) was removed in Month 1 Phase C.
Demo behaviour is now per-organisation, driven by the
`organizations.is_demo` column. When that flag is `true`, repositories serve
data from curated fixtures instead of the live database.

Unauthenticated routes (e.g. `GET /api/v1/public/stats`) have no caller-
supplied org context. Any future public route that needs fixture-backed
data must resolve to the canonical **Public Demo** organisation seeded by
[`backend/scripts/seed_demo_org.py`](../backend/scripts/seed_demo_org.py)
— do not introduce a parallel "global demo" switch.

## Data lifecycle (Month 1 Phase C2)

| Operation                                         | Endpoint                                    | Audit-log action       |
|---------------------------------------------------|---------------------------------------------|------------------------|
| Hard-delete org + every tenant-scoped row         | `DELETE /api/v1/organizations/{id}`         | `organization.delete`  |
| Stream full JSON export of the org's rows         | `GET /api/v1/organizations/{id}/export`     | `organization.export`  |
| Manual retention sweep (live since Month 4; prunes) | `POST /api/v1/organizations/{id}/retention/run` | (none; logged only) |

Both write a row to `audit_log` capturing `actor_user_id`, `org_id`, and
per-table counts (export and delete only; the retention sweep writes no audit
row). The retention policy is documented in
[`backend/app/services/retention.py`](../backend/app/services/retention.py)
and enforced by the sweep in `run_retention_sweep` (same file, line 120);
the manual route is
[`data_lifecycle.py`](../backend/app/api/routes/v1/data_lifecycle.py) line 292.

## Audit checklist (before merging changes to the dashboard)

1. Did you add or rename a widget? Add / update its entry in
   `backend/app/services/data_status.py` first.
2. Did you change a dataset's backing (e.g. static → real)? Update the
   `status` field — the frontend badge will pick it up automatically.
3. Cross-check the running dashboard: every widget must show a badge.
   Open `/?tab=overview` on staging — no unlabeled widgets.
4. If a widget pulls from multiple datasets, pick the *least confident*
   status (e.g. real + static → static) so we don't overpromise.
