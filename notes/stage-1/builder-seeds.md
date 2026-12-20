# Builder tuning seeds (stage 1)

Planner settings were chosen on these seeds only; measure on others.

| Seeds | Quarter shape passed to `make_quarter` |
|---|---|
| 101-106 | defaults |
| 111-116 | deployments=60, advisories=150 |
| 121-126 | deployments=300, advisories=600, packages=100, teams=20, days=90 |

Seed 1 was also used once for a first smoke run over HTTP.
