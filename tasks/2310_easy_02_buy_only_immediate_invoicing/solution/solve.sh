#!/bin/bash
# Harbor oracle solution script for 24U Half-Height Rack Cabinet

set -eo pipefail

echo "=== Executing Optimal Solution ==="
echo "Scenario: 2310 - 24U Half-Height Rack Cabinet"

for _ in $(seq 1 180); do
    if [ -f /tmp/saas_setup_complete ] && curl -sf "http://127.0.0.1:8069/web/database/selector" >/dev/null 2>&1; then
        break
    fi
    sleep 1
done

if ! [ -f /tmp/saas_setup_complete ]; then
    echo "Setup marker not found; environment initialization is incomplete"
    exit 1
fi

# Install dependencies
uv pip install --system -q "odoo-client-lib==2.0.2" 2>/dev/null || true

# Execute the optimal plan via JSON-2 API
python3 /solution/solver.py

echo ""
echo "=== Solution Summary ==="
echo "Total revenue: \$20180.64"
echo "Total cost: \$12079.11"
echo "Accounting margin: 40.1%"
echo "Required new-spend margin: 26.1%"
echo "Spend-backed revenue: \$12612.90"
echo "New spend: \$7627.35"
echo "Actual new-spend margin: 39.5%"
