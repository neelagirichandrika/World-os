# Roadmap

Task-level plans with acceptance criteria are in `CODEX_TASKS.md` (B0 to B9) and `ANTIGRAVITY_TASKS.md` (W1 to W8).

| Phase | Outcome | Tasks |
|---|---|---|
| 0 Foundation (done, partly unverified) | Repo layout, contracts, fixture, specs, steering, CI definition | |
| 1 Verify and bootstrap | Python toolchain verified, schema generated (**done**), web types generated, viewer shell on fixture | B0 (done), W1, W2 |
| 2 Spatial engine | Queries and relationships (**done**), routing | B1 (done), B3 (done except `blocks`), B2 |
| 3 API and import | Persistence, auth, queries endpoint, asset lifecycle, GLB import | B4, B5, B6, W3, W4, W5 |
| 4 Natural language | AI translation and UI | B7, W6 |
| 5 Simulation | Scenarios, reproducibility, UI | B8, W7 |
| 6 Splats and sharing | Spark.js layer, proxy alignment, member management | W8, extra member endpoints |
| 7 Hardening and AWS | Terraform, WAF, multi-AZ, observability, load tests | B9 and infra |

Post-MVP: vision-based labelling (browser-rendered views), sharing by link, multi-level buildings, real-time collaboration, job-based simulations.
