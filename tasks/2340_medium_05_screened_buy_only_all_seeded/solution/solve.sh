#!/bin/bash
# Harbor oracle solution script for Balance Table Anti-Vibration

set -eo pipefail

echo "=== Executing Optimal Solution ==="
echo "Scenario: 2340 - Balance Table Anti-Vibration"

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
echo "Total revenue: \$35081.22"
echo "Total cost: \$21341.56"
echo "Accounting margin: 39.2%"
echo "Required new-spend margin: 25.2%"
echo "Spend-backed revenue: \$0.00"
echo "New spend: \$0.00"
echo "Actual new-spend margin: n/a (no new spend)"
