# Builder tuning seeds (stage 2)

Planner settings were compared on these seeds; measure on others.

| Seeds | Quarter shape passed to `make_quarter` |
|---|---|
| 301-306 | defaults (settings compared here) |
| 401-406 | defaults (final measurement) |
| 411-413 | deployments=300, advisories=600, packages=100, teams=20, days=180 (final measurement) |
| 421-426 | deployments=60, advisories=150 (final measurement) |
| 431 | largest shape, days=180, used to time a quarter over HTTP |
