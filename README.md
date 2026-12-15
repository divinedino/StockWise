# StockWise

Intelligent inventory management platform for small and medium businesses.
Phase 1 (Foundation): project scaffolding, database core, and authentication.

## Stack

- Backend: Python, FastAPI, SQLAlchemy
- Frontend: Jinja2 templates, HTML, CSS, JavaScript
- Database: SQLite during development, PostgreSQL for production
- Testing: Pytest

## Project layout

```
app/
  config.py        Environment and settings
  database.py      Engine, session factory, declarative base
  main.py          Application factory
  security.py      Password hashing (bcrypt)
  deps.py          Shared FastAPI dependencies (current user, db session)
  templating.py    Jinja2 environment and render helper
  models/          SQLAlchemy models (user, business, membership)
  schemas/         Pydantic validation schemas
  services/        Business logic (auth_service)
  routes/          FastAPI routers (auth, pages)
  templates/       Jinja2 HTML templates
  static/          CSS / JS assets
tests/             Pytest suite
run.py             Development entry point
```

## Running locally

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python run.py
```

Then open http://127.0.0.1:8000

Configuration is read from environment variables (all optional):

- `STOCKWISE_DATABASE_URL` (default `sqlite:///./stockwise.db`)
- `STOCKWISE_SECRET_KEY` (session signing key; set a strong value in production)

## Tests

```
pytest
```
