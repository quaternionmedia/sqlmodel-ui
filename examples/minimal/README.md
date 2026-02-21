# Minimal Example

Demonstrates the full integration in ~15 lines of application code.

## Run

```bash
cd examples/minimal
pip install sqlmodel-ui
uvicorn main:app --reload
```

## URLs

| URL | What you get |
|-----|-------------|
| `http://localhost:8000/ui/server` | Sortable, paginated Panel table |
| `http://localhost:8000/api/ui/server` | JSON data API (paginated) |
| `http://localhost:8000/api/ui/server/1` | Single record JSON |
| `http://localhost:8000/docs` | FastAPI OpenAPI docs |
