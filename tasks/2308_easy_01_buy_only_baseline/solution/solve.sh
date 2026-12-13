#!/bin/bash
# Harbor oracle solution script for Wall-Mount Acoustic Tile Set

set -eo pipefail

echo "=== Executing Optimal Solution ==="
echo "Scenario: 2308 - Wall-Mount Acoustic Tile Set"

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
echo "Total revenue: \$7897.12"
echo "Total cost: \$4486.56"
echo "Accounting margin: 43.2%"
echo "Required new-spend margin: 24.3%"
echo "Spend-backed revenue: \$2820.40"
echo "New spend: \$1541.40"
echo "Actual new-spend margin: 45.3%"
