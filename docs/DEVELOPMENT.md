# Development and testing

## Toolchain

- Python 3.12
- Node.js 22 and npm
- GDAL system libraries and CLI tools for Rasterio
- Docker Compose v2 for the full dependency stack

## Full stack

~~~bash
cp .env.example .env
# Edit .env and replace every CHANGE_ME value.
docker compose up --build -d
docker compose ps
~~~

On Windows PowerShell use `Copy-Item .env.example .env`.

## Backend

~~~bash
python -m venv .venv
source .venv/bin/activate  # PowerShell: .venv\Scripts\Activate.ps1
pip install -r backend/requirements.txt
cd backend
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
~~~

The backend reads the root `.env` file when present. SQLite/local storage/in-process tasks support lightweight development; use PostgreSQL/PostGIS, S3-compatible storage, Redis, and Celery for production-like testing.

## Frontend

~~~bash
cd frontend
npm ci
npm run dev
~~~

The default API URL is `http://localhost:8000/api`. Set `NEXT_PUBLIC_API_BASE_URL` before starting/rebuilding Next.js if the API runs elsewhere.

## Quality gates

Backend commands from repository root:

~~~bash
ruff check backend ml_models
bandit -r backend/app ml_models -ll
pip-audit -r backend/requirements.txt
pytest backend/tests -v
~~~

Frontend commands from `frontend/`:

~~~bash
npm ci
npm run typecheck
npm run lint
npm test
npm run build
npm audit --audit-level=high
~~~

## CI behavior

GitHub Actions runs backend and frontend checks on pushes and pull requests targeting `main`. Backend checks include Ruff, Bandit, pip-audit, and Pytest. Frontend checks include TypeScript, ESLint, Vitest, production build, and npm audit.

The current frontend lockfile includes Rollup optional-dependency metadata but omits the Linux x64 native package entry. CI installs the exact Rollup version's Linux native binary after `npm ci` without changing the lockfile. If regenerating the lockfile, verify clean installs on Linux and Windows before removing this workaround.

## Test guidance

- Use small synthetic rasters for deterministic geospatial tests.
- Cover CRS, NoData, band mapping, invalid-band, bounds, XYZ/TMS conversion, and out-of-footprint tiles.
- Keep frontend tests independent of external basemap services; mock browser geolocation, network requests, and MapLibre as needed.
- Run a production build after tests. Passing typecheck alone does not prove Next.js can compile.
- Unit tests do not prove that a real imagery provider, object store, or trained model is available at runtime.
