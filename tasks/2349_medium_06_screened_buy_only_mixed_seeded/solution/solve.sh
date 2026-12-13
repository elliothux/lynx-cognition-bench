#!/bin/bash
# Harbor oracle solution script for Fiber Optic Trunk Assembly

set -eo pipefail

echo "=== Executing Optimal Solution ==="
echo "Scenario: 2349 - Fiber Optic Trunk Assembly"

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
echo "Total revenue: \$61428.00"
echo "Total cost: \$31966.40"
echo "Accounting margin: 48.0%"
echo "Required new-spend margin: 27.5%"
echo "Spend-backed revenue: \$15357.00"
echo "New spend: \$8256.20"
echo "Actual new-spend margin: 46.2%"
