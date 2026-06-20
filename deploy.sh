#!/bin/bash
# deploy.sh — Deploy Job Market Pipeline to Hetzner Server
# ============================================================
# Run this ON the server after cloning the repo
# Usage: bash deploy.sh
# ============================================================

set -e

echo "========================================="
echo "  Job Market Pipeline — Deployment"
echo "========================================="

# 1. Create .env if it doesn't exist
if [ ! -f .env ]; then
    echo "Creating .env from template..."
    cp .env.example .env
    echo ""
    echo "⚠️  EDIT .env with your real values:"
    echo "    nano .env"
    echo "    - Set POSTGRES_PASSWORD"
    echo "    - Set WEBHOOK_URL (Discord webhook)"
    echo ""
    echo "Then run this script again."
    exit 1
fi

# 2. Build and start containers
echo "Building and starting containers..."
docker-compose up -d --build db dashboard
echo ""

# 3. Wait for PostgreSQL to be ready
echo "Waiting for PostgreSQL to start..."
sleep 5

# 4. Run pipeline once to populate data
echo "Running pipeline for first data population..."
docker-compose run --rm pipeline python main.py
echo ""

# 5. Set up cron job
CRON_CMD="0 2 * * * cd /opt/job-market-pipeline && docker-compose run --rm pipeline python main.py >> /opt/job-market-pipeline/logs/cron.log 2>&1"

# Check if cron job already exists
if crontab -l 2>/dev/null | grep -q "job-market-pipeline"; then
    echo "Cron job already exists — skipping"
else
    echo "Adding nightly cron job (2:00 AM)..."
    (crontab -l 2>/dev/null; echo "$CRON_CMD") | crontab -
    echo "Cron job added."
fi

echo ""
echo "========================================="
echo "  ✅ Deployment Complete!"
echo "========================================="
echo ""
echo "Dashboard:  http://46.225.208.197:8530"
echo "            (direct, before nginx setup)"
echo ""
echo "Next steps:"
echo "  1. Add nginx location block (see nginx/job-market.conf)"
echo "  2. Reload nginx: sudo nginx -t && sudo systemctl reload nginx"
echo "  3. Access via: http://46.225.208.197/job-market/"
echo ""
echo "Useful commands:"
echo "  docker-compose logs -f dashboard    # watch dashboard logs"
echo "  docker-compose logs -f db           # watch database logs"
echo "  docker-compose run --rm pipeline python main.py   # manual run"
echo "  docker-compose down                 # stop everything"
echo "  docker-compose up -d                # restart everything"
echo ""
