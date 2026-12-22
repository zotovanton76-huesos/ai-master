# AI MASTER

AI tools platform — Russian/English frontend with FastAPI backend and Gemini API.

## Structure
- `frontend/index.html` — responsive landing page and AI playground
- `backend/main.py` — registration, login, plans, credit balance, Gemini generation
- `backend/requirements.txt` — Python dependencies
- `backend/.env.example` — environment variable template

## Railway deployment
Deploy the `backend` directory as a Railway service. Set:
- `GEMINI_API_KEY`
- `APP_SECRET` (long random secret)
- `GEMINI_MODEL` (model available in your Google AI account)
- `CORS_ORIGINS` (your frontend origin)

Attach persistent storage and set `DATABASE_PATH` to a file on that volume.

## Important status
Payment processing is NOT implemented yet. Plan prices and credit packs are display/configuration values only. Do not accept payments until a payment provider, signed webhooks, subscription lifecycle, and idempotent credit grants are implemented and tested. Credit costs must be tuned against actual Gemini API usage.
