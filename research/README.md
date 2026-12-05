# research/

Research code is implemented in the backend package so the API, the UI workbenches and the tests share one implementation:

| Area | Code | Method documentation |
|---|---|---|
| Measurement fusion workbench | `backend/app/research/fusion.py` | documentation/SCIENTIFIC_RESEARCH_METHODOLOGY.md §Fusion |
| Civilian graph navigation | `backend/app/research/navigation.py` | §Navigation |
| QIO benchmarking | `backend/app/research/qio.py` | documentation/QIO_BENCHMARKING.md |
| Health-anomaly models | `backend/app/research/health_model.py`, `backend/app/services/models_registry.py` | documentation/AI_MODEL_GOVERNANCE.md |
| Research job runner | `backend/app/services/research_jobs.py` | API: `/api/research/*` |
