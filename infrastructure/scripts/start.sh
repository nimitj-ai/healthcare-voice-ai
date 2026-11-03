#!/usr/bin/env bash
# ==============================================================================
# Healthcare Voice AI — One-click Startup Script
# ==============================================================================
set -e

DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
cd "$DIR"

echo "===================================================================="
echo "  Healthcare Voice AI — Bilingual Voice Receptionist"
echo "===================================================================="

if [ -f .env ]; then
  echo "✓ Loaded environment variables from .env"
else
  echo "⚠️ .env not found, copying from .env.example..."
  cp .env.example .env
fi

# Check docker availability
if command -v docker >/dev/null 2>&1 && docker compose version >/dev/null 2>&1; then
  echo "Starting PostgreSQL, Redis, n8n, and Backend via Docker Compose..."
  docker compose up -d
  echo ""
  echo "🚀 Services running:"
  echo "  - Web App & Patient Voice UI: http://localhost:8000/app/"
  echo "  - Backend API Docs:           http://localhost:8000/api/docs"
  echo "  - n8n Automation Engine:      http://localhost:5678"
  echo "  - PostgreSQL:                 localhost:5432"
else
  echo "Docker not detected or not active. You can run directly via Python:"
  echo "  cd backend && uvicorn app.main:app --reload --port 8000"
  echo "And open frontend at: http://localhost:8000/app/"
fi

echo "===================================================================="
