# PaperLabs Playground Backend

## Local Development (PostgreSQL + Redis)

### 1) Start infrastructure

```powershell
docker compose up -d
```

### 2) Run database migrations

```powershell
.\venv\Scripts\Activate.ps1
alembic upgrade head
```

### 3) Start API

```powershell
python -m uvicorn app.main:app --reload --port 8000
```

### 4) Verify

- Health: `http://127.0.0.1:8000/health`
- Docs: `http://127.0.0.1:8000/docs`

### 5) Local ports

- PostgreSQL: `localhost:5433`
- Redis: `localhost:6379`
