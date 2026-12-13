#!/bin/bash
# Harbor oracle solution script for 12U Wall-Mount Enclosure

set -eo pipefail

echo "=== Executing Optimal Solution ==="
echo "Scenario: 2317 - 12U Wall-Mount Enclosure"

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
echo "Total revenue: \$20555.84"
echo "Total cost: \$11896.10"
echo "Accounting margin: 42.1%"
echo "Required new-spend margin: 25.0%"
echo "Spend-backed revenue: \$8993.18"
echo "New spend: \$5201.00"
echo "Actual new-spend margin: 42.2%"
