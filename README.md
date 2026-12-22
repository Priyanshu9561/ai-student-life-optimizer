# AI Student Life Optimizer
Flask REST API (`api.py`) + static frontend (`frontend/`). The model is trained on **synthetic data** (demo only).
"Critical" and any `(rule)` label come from rules, not the model. Blank academic fields are median-imputed.
`app.py` and `planner.py` are the earlier version and are not used by the new API.

## Run locally
    pip install -r requirements.txt
    mkdir -p data model && python train_model.py
    flask --app api run
    python -m http.server 5500 -d frontend   # second terminal, open http://localhost:5500

## Deploy
1. **Neon:** create a project, copy the connection string.
2. **Render** (Python Web Service, repo root):
   - Build: `pip install -r requirements.txt && mkdir -p data model && python train_model.py`
   - Start: `gunicorn api:app`; health check path `/api/health`
   - Env: `DATABASE_URL`, `SECRET_KEY` (long random), `FLASK_ENV=production`, `FRONTEND_URL`
3. **Vercel:** import the repo, Root Directory `frontend`, preset "Other". Put the Render URL in `frontend/config.js`.
4. Set Render `FRONTEND_URL` to the Vercel URL (no trailing slash) and redeploy.

## API
`POST /api/auth/register|login` · `GET|POST /api/tasks` · `PUT|PATCH|DELETE /api/tasks/<id>` (PATCH toggles done)
`POST /api/planner/generate` · `GET /api/planner` · `PATCH /api/planner/<id>` · `GET /api/dashboard` · `GET /api/health`
Send `Authorization: Bearer <token>`.
