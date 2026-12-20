# Builder tuning seeds (stage 1)

Planner settings were chosen on these seeds only; measure on others.

| Seeds | Quarter shape passed to `make_quarter` |
|---|---|
| 101-106 | defaults |
| 111-116 | deployments=60, advisories=150 |
| 121-126 | deployments=300, advisories=600, packages=100, teams=20, days=90 |
| 201-206 | defaults (checked the advisory-history factor) |
| 211-216 | days=180 (checked the advisory-history factor) |

Seed 131 (largest shape, days=180) was used to time quarters over HTTP.
Seed 1 was also used once for a first smoke run over HTTP.
