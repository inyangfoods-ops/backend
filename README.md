# EtteFoods

Quick commands for local development and production-like testing.

The Django backend now lives in the top-level `backend/` folder. From the repo root, start with:

```powershell
cd backend
```

## Setup

Create or update your environment variables in [`.env.example`](./.env.example) and your local `backend/ettefoods/.env` file.

Install dependencies:

```powershell
venv\Scripts\pip.exe install -r requirements.txt
```

## Development

Start the Django development server:

```powershell
.\run_dev.ps1
```

Optional examples:

```powershell
.\run_dev.ps1 -Port 8001
.\run_dev.ps1 -Host 0.0.0.0 -Port 8000
```

## Production-Like Local Server

Start the Windows-friendly production-like server with Waitress:

```powershell
.\run_prod.ps1
```

Optional examples:

```powershell
.\run_prod.ps1 -Port 8081
.\run_prod.ps1 -Host 0.0.0.0 -Port 8080 -Threads 6
```

## Database

Apply migrations:

```powershell
venv\Scripts\python.exe manage.py migrate
```

Check whether migrations are pending:

```powershell
venv\Scripts\python.exe manage.py migrate --check
```

## Static Files

Run a production-style static build:

```powershell
venv\Scripts\python.exe manage.py collectstatic --noinput
```

Run deploy checks:

```powershell
venv\Scripts\python.exe manage.py check --deploy
```

## Tests

Run the test suite:

```powershell
venv\Scripts\python.exe manage.py test
```

## Linux Production

Gunicorn does not run on Windows. On a Linux server or container, use:

```bash
gunicorn ettefoods.wsgi:application --bind 0.0.0.0:8000 --workers 3 --timeout 120
```
