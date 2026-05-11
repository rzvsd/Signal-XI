# License Audit

No external code has been imported into `src/fp` in this pass.

| Repo / Package | URL | License Seen | Reuse Status | Allowed Use | Review Date | Notes |
|---|---|---|---|---|---|---|
| ML-KULeuven/soccer_xg | https://github.com/ML-KULeuven/soccer_xg | TBD | Research only | Methodology study only until license review | TBD | Optional Phase 13 lab. |
| msoczi/football_predictions | https://github.com/msoczi/football_predictions | TBD | Research only | Reimplement ideas cleanly | TBD | Feature-engineering reference. |
| Amar0302/FootballMatchPredictionPoisson | https://github.com/Amar0302/FootballMatchPredictionPoisson | TBD | Research only | Conceptual Poisson baseline reference | TBD | Implement our own model. |
| kochlisGit/ProphitBet | https://github.com/kochlisGit/ProphitBet | TBD | Research only | Product-flow reference only | TBD | Do not reuse scraping pipeline. |
| penaltyblog | https://github.com/martineastwood/penaltyblog | TBD | Optional dependency later | Library adapter after compatibility review | TBD | Phase 9 candidate. |
| soccerdata | https://github.com/probberechts/soccerdata | TBD | Experiment only | Research helper, not production runtime | TBD | Avoid scraping-heavy production dependency. |
| StatsBomb Open Data | https://github.com/statsbomb/open-data | Open data terms with attribution requirements | Public data adapter only | Use data with required attribution; do not copy proprietary model code | 2026-05-05 | Keyless event ingestion implemented from raw public JSON. |

## Policy

- No-license repos are inspiration only.
- MIT/Apache code requires attribution and license compliance before reuse.
- Scrapers are not production data sources.
- Provider terms must be re-checked before commercial or paid integrations.
