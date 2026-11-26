# PharmForYou - Digital Pharmacy Platform

## Tech Stack
- Backend: FastAPI, SQLAlchemy, PostgreSQL (Render managed)
- Frontend: Vanilla JS + Tailwind CSS
- Testing: pytest, httpx, Locust
- Deployment: Render (Docker + render.yaml)

## Local Development
```bash
cd backend
python -m venv venv
.\venv\Scripts\activate  # Windows
pip install -r requirements.txt
python init_db.py
uvicorn app.main:app --reload
```
Frontend: open `frontend/pages/index.html` in browser

## Running Tests
```bash
cd backend
pytest tests/ -v
pytest tests/unit/ -v
pytest tests/integration/ -v
pytest tests/e2e/ -v
pytest tests/security/ -v
pytest -m performance -v
```

## Performance Testing (Locust)
```bash
cd backend
pip install locust
locust -f tests/performance/locustfile.py --host=http://localhost:8000
# Open http://localhost:8089 | Users: 100, Spawn rate: 10
```

## Running with Docker
```bash
docker build -t pharmforyou .
docker run -p 8000:8000 --env-file .env pharmforyou
```

## Environment Variables
| Variable | Description | Required | Default |
|----------|-------------|----------|---------|
| DATABASE_URL | Database URI | Yes | sqlite:///./pharmforyou.db |
| SECRET_KEY | JWT signing key | Yes | - |
| ALGORITHM | JWT algorithm | No | HS256 |
| ACCESS_TOKEN_EXPIRE_MINUTES | Token TTL | No | 30 |
| TAX_RATE | Sales tax rate | No | 0.08 |
| ENCRYPTION_KEY | File encryption key | Yes | - |
| CORS_ORIGINS | CORS allowlist | No | * |
| RATE_LIMIT_PER_MINUTE | Rate limit | No | 60 |

## Deploying to Render (CI/CD)
1. Push repo to GitHub
2. Go to https://dashboard.render.com/blueprints
3. New Blueprint → connect repo
4. Render auto-provisions the web service + PostgreSQL DB from `render.yaml`
5. Set `SECRET_KEY` and `ENCRYPTION_KEY` in Render dashboard env (or let `render.yaml` generate them)
6. Push to `main` → auto-deploy

## API Reference
| Method | Path | Auth | Description |
|--------|------|------|-------------|
| POST | /api/v1/auth/register | No | Register user |
| POST | /api/v1/auth/login | No | Login (JWT) |
| GET | /api/v1/auth/me | Yes | Current user |
| GET | /api/v1/products/ | Yes | List products |
| GET | /api/v1/products/{id} | Yes | Get product |
| GET | /api/v1/products/categories/ | Yes | List categories |
| POST | /api/v1/orders/ | Yes | Create order |
| GET | /api/v1/orders/my-orders | Yes | My orders |
| GET | /api/v1/orders/{id} | Yes | Order detail |
| POST | /api/v1/orders/{id}/mock-checkout | Yes | Mock checkout |
| GET | /api/v1/cart/ | Yes | View cart |
| POST | /api/v1/cart/items | Yes | Add to cart |
| PUT | /api/v1/cart/items/{id} | Yes | Update quantity |
| DELETE | /api/v1/cart/items/{id} | Yes | Remove item |
| POST | /api/v1/cart/apply-discount | Yes | Apply discount |
| DELETE | /api/v1/cart/ | Yes | Clear cart |
| POST | /api/v1/prescriptions/upload | Yes | Upload prescription |
| GET | /api/v1/pharmacist/pending-orders | Pharmacist | Pending orders |
| POST | /api/v1/pharmacist/verify-order | Pharmacist | Verify order |
| GET | /api/v1/inventory/low-stock | Pharmacist | Low stock |
| GET | /health | No | Health check |

## Testing Levels
- Unit: `tests/unit/` – cart math, tax, discounts, sanitization
- Integration: `tests/integration/` – auth, catalog, orders, checkout + inventory
- E2E: `tests/e2e/` – full customer journey
- Security: `tests/security/` – XSS, SQLi, JWT, input validation
- Performance: `tests/performance/` – Locust script

## Architecture
- PostgreSQL via SQLAlchemy ORM with QueuePool (pool_size=5, max_overflow=10)
- JWT auth with bcrypt password hashing
- Rate limiting via slowapi
- Security headers + XSS sanitization middleware
- Prometheus metrics at `/metrics`
- Hi
