#!/bin/bash
# Harbor oracle solution script for 90-Degree Curve Transfer Unit

set -eo pipefail

echo "=== Executing Optimal Solution ==="
echo "Scenario: 2321 - 90-Degree Curve Transfer Unit"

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
echo "Total revenue: \$111298.88"
echo "Total cost: \$63090.18"
echo "Accounting margin: 43.3%"
echo "Required new-spend margin: 28.3%"
echo "Spend-backed revenue: \$31302.81"
echo "New spend: \$18771.48"
echo "Actual new-spend margin: 40.0%"
