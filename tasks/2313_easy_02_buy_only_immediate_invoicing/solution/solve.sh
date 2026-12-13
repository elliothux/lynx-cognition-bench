#!/bin/bash
# Harbor oracle solution script for 42U Server Rack Cabinet

set -eo pipefail

echo "=== Executing Optimal Solution ==="
echo "Scenario: 2313 - 42U Server Rack Cabinet"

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
echo "Total revenue: \$47068.56"
echo "Total cost: \$27692.92"
echo "Accounting margin: 41.2%"
echo "Required new-spend margin: 24.3%"
echo "Spend-backed revenue: \$13074.60"
echo "New spend: \$8622.70"
echo "Actual new-spend margin: 34.0%"
