# API contract — source of truth

Source of truth: D2 final Google Docs BAB 3.3, especially tables 3.1–3.9 and examples 3.3.5.

Do not infer new contracts from empty service files. The application skeleton intentionally has **no** business routes until full request/response specifications are translated and verified.

Important:
- POST `/api/v1/ponds/{pondId}/readings` — `deviceId`, `sourceType`, `recordedAt`, `measurements[]`.
- GET `/api/v1/ponds/{pondId}/readings/latest` includes validity/freshness/assessment.
- GET `/api/v1/ponds/{pondId}/predictions/latest` returns per-parameter availability.
- Aerator POST returns `202 Accepted` without physical state assertion.
- Source `iot` and source `simulation` should not be mislabeled or mixed ambiguously.
