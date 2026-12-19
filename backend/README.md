# JARVIS Backend (FastAPI)

Modular monolith backend for JARVIS built with Python 3.12 and FastAPI.

## Setup

```bash
cd backend
python -m venv .venv
# Windows PowerShell:
.venv\Scripts\Activate.ps1
pip install -e ".[dev]"
```

## Run Locally

```bash
uvicorn app.main:app --host 0.0.0.0 --port 8000 --reload
```

- Swagger UI: `http://localhost:8000/docs`
- OpenAPI JSON: `http://localhost:8000/openapi.json`
- Health endpoints:
  - `GET /health/live`
  - `GET /health/ready`
  - `GET /health/startup`

## Quality & Tests

```bash
pytest --cov=app --cov-report=term-missing
ruff check app tests scripts
mypy app
python scripts/check_connections.py
```
