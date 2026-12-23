# StockWise

**Inventory, sales, and demand forecasting for growing businesses.**

StockWise helps businesses organize products, track sales and stock activity,
and plan replenishment using forecasts based on sales history.

## Screenshots

These screens show the sample demo workspace.

### Dashboard

![StockWise dashboard showing sales, inventory, and catalog health](docs/screenshots/dashboard.png)

### Stock activity

![StockWise stock activity with movement filters and recent changes](docs/screenshots/stock-activity.png)

### Demand forecast

![StockWise demand forecast with reorder recommendations and demand trends](docs/screenshots/demand-forecast.png)

## Stack

- Backend: Python, FastAPI, SQLAlchemy
- Frontend: Jinja2 templates, HTML, CSS, JavaScript
- Database: SQLite during development, PostgreSQL for production
- Visualisation: Plotly (vendored plotly.min.js served from /static)
- Forecasting: daily demand with capped outliers and exponential smoothing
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
  services/        Business logic (auth, category, product, sale, movement, report, forecast, membership)
  routes/          FastAPI routers (auth, categories, products, sales, movements, reports, forecast, members, pages)
  templates/       Jinja2 HTML templates
  static/          CSS / JS assets
  migrate.py       Alembic CLI wrapper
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

## Desktop app

The same application also runs as a native desktop window via PyWebView:

```
python desktop.py
```

It starts uvicorn on a free localhost port in a background thread, runs
migrations first, and opens the UI in a native window. The desktop build keeps
its SQLite database and session key under `%LOCALAPPDATA%\StockWise` (override
with `STOCKWISE_DATA_DIR`); explicit `STOCKWISE_DATABASE_URL` and
`STOCKWISE_SECRET_KEY` values are honoured unchanged, so the desktop and web
flows can point at the same database. Closing the window stops the server.
`STOCKWISE_DESKTOP_HEADLESS=1` runs the launcher without a window for
automated checks.
