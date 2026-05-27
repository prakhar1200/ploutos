#!/usr/bin/env bash
# ─────────────────────────────────────────────────────────────
# scripts/push-to-github.sh
#
# Usage:
#   chmod +x scripts/push-to-github.sh
#   ./scripts/push-to-github.sh YOUR_GITHUB_USERNAME
#
# Prerequisites:
#   - git installed
#   - gh CLI installed (brew install gh) OR create the repo manually first
#   - You are authenticated: gh auth login
# ─────────────────────────────────────────────────────────────

set -euo pipefail

GITHUB_USER="${1:-}"
REPO_NAME="ploutos"

if [ -z "$GITHUB_USER" ]; then
  echo "Usage: $0 YOUR_GITHUB_USERNAME"
  exit 1
fi

REPO_URL="https://github.com/${GITHUB_USER}/${REPO_NAME}.git"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " Pushing Ploutos to GitHub"
echo " Repo: ${REPO_URL}"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# Step 1: Create the repo on GitHub (requires gh CLI)
if command -v gh &>/dev/null; then
  echo "→ Creating GitHub repo via gh CLI..."
  gh repo create "${REPO_NAME}" \
    --public \
    --description "Ploutos — AI-powered 0DTE SPX options trading agent" \
    --homepage "https://github.com/${GITHUB_USER}/${REPO_NAME}" \
    || echo "   (repo may already exist — continuing)"
else
  echo "⚠  gh CLI not found. Please create the repo manually at:"
  echo "   https://github.com/new"
  echo "   Name it: ${REPO_NAME}"
  echo "   Then press Enter to continue..."
  read -r
fi

# Step 2: Init git if needed
if [ ! -d ".git" ]; then
  echo "→ Initialising git..."
  git init
  git branch -M main
fi

# Step 3: Stage everything
echo "→ Staging files..."
git add .

# Step 4: Initial commit
echo "→ Creating initial commit..."
git commit -m "feat: initial Ploutos v0.1 scaffold

- market-data-service: Polygon WebSocket + FeatureEngine (RSI, VWAP)
- agent-reasoning-service: Claude API + SPX 0DTE strategy skill
- notification-service: pluggable channels (Telegram, webhook, null)
- observability-service: PostgreSQL schema + analytics REST API
- ploutos-core: shared event schemas + EventBus adapter
- docker-compose: full local stack (Redis, Postgres, Traefik)
- CI: GitHub Actions lint + test + docker build

Apache 2.0 — see LICENSE"

# Step 5: Push
echo "→ Setting remote and pushing..."
git remote remove origin 2>/dev/null || true
git remote add origin "${REPO_URL}"
git push -u origin main

echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " Done! Ploutos is live at:"
echo " ${REPO_URL}"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
