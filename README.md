# StockWise

Intelligent inventory management platform for small and medium businesses.
Phase 1 (Foundation): project scaffolding, database core, and authentication.

## Stack

- Backend: Python, FastAPI, SQLAlchemy
- Frontend: Jinja2 templates, HTML, CSS, JavaScript
- Database: SQLite during development, PostgreSQL for production
- Visualisation: Plotly (vendored plotly.min.js served from /static)
- Forecasting: scikit-learn linear regression over daily demand history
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
  models/          SQLAlchemy models (user, business, membership, category, product, sale, movement)
  schemas/         Pydantic validation schemas
  ml/              Pure forecasting functions (demand projection, reorder sizing)
  services/        Business logic (auth, category, product, sale, movement, report, forecast)
  routes/          FastAPI routers (auth, categories, products, sales, movements, reports, forecast, pages)
  templates/       Jinja2 HTML templates
  static/          CSS / JS assets
app/  (application package; app.migrate is the Alembic CLI wrapper)
migrations/       Alembic environment and versioned schema revisions
tests/            Pytest suite
run.py            Development entry point
```

## Running locally

```
python -m venv venv
venv\Scripts\activate
pip install -r requirements.txt
python -m app.migrate upgrade
python run.py
```

Then open http://127.0.0.1:8000

Schema changes are managed with Alembic. After editing models in `app/models/`,
draft the next revision, review it, then upgrade:

```
python -m app.migrate revision -m "add column"
python -m app.migrate upgrade
```

Tests build their schema straight from the models via metadata, so they do not
run migrations; `tests/test_migrations.py` exercises the real migration files.

Configuration is read from environment variables (all optional):

- `STOCKWISE_DATABASE_URL` (default `sqlite:///./stockwise.db`; use a
  PostgreSQL URL such as
  `postgresql+psycopg://user:pass@host/stockwise` for production)
- `STOCKWISE_SECRET_KEY` (session signing key; set a strong value in production)

## Tests

```
pytest
```
