# D3 test evidence rules

Write for each test: case ID, requirement, precondition, input, steps, expected result, observed result, status, date, proof location, tester.

Initial scaffold smoke checks: `/health`, `/ready`, React page, and CI. These are infrastructure-only, **not** completion of business requirements.

Data quality tests must cover invalid/unavailable/stale readings; prediction evaluation uses time split and MAE/RMSE per parameter; remote aerator tests cover authorization, queued/acknowledged vs executed, timeout and duplicates.
