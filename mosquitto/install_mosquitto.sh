#!/usr/bin/env bash
# =============================================================
#  ROVER CCP — Raspberry Pi Mosquitto Setup Script
#  Run this ON the Raspberry Pi:
#      chmod +x install_mosquitto.sh && sudo ./install_mosquitto.sh
# =============================================================
set -euo pipefail

CONF_DIR="/etc/mosquitto/conf.d"
CONF_FILE="$CONF_DIR/rover_swarm.conf"
LOG_DIR="/var/log/mosquitto"
DATA_DIR="/var/lib/mosquitto"

echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " ROVER CCP — Mosquitto Installer"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"

# ── 1. Install Mosquitto ──────────────────────────────────────
echo ""
echo "▶  Updating package lists …"
apt-get update -qq

echo "▶  Installing mosquitto + mosquitto-clients …"
apt-get install -y mosquitto mosquitto-clients

# ── 2. Write configuration ────────────────────────────────────
echo ""
echo "▶  Writing broker configuration to $CONF_FILE …"

cat > "$CONF_FILE" <<'EOF'
# ============================================================
#  ROVER CCP — Mosquitto Broker Configuration
# ============================================================

# Standard MQTT port — used by Python rover twins and backend
listener 1883
protocol mqtt

# WebSocket port — used by the browser dashboard
# Browsers cannot speak raw TCP; WebSocket is their "door" in.
listener 9001
protocol websockets

# Anonymous access (fine for a closed local network)
allow_anonymous true

# Retain messages on disk so a Pi reboot doesn't wipe last-known positions
persistence true
persistence_location /var/lib/mosquitto/

# Logging
log_dest file /var/log/mosquitto/mosquitto.log
log_type error
log_type warning
log_type notice
log_type information

# Message limits
message_size_limit 65536
max_queued_messages 1000
EOF

echo "   Config written ✓"

# ── 3. Fix permissions ────────────────────────────────────────
echo ""
echo "▶  Setting permissions …"
chown -R mosquitto:mosquitto "$DATA_DIR" "$LOG_DIR" 2>/dev/null || true

# ── 4. Enable and restart Mosquitto ──────────────────────────
echo ""
echo "▶  Enabling and (re)starting Mosquitto …"
systemctl enable mosquitto
systemctl restart mosquitto
sleep 1

# ── 5. Verify ─────────────────────────────────────────────────
echo ""
echo "▶  Service status:"
systemctl is-active mosquitto && echo "   mosquitto is ACTIVE ✓" \
    || echo "   ❌ mosquitto failed to start — check: journalctl -u mosquitto"

echo ""
echo "▶  Open ports:"
ss -tlnp | grep -E "1883|9001" | awk '{print "   " $0}' \
    || echo "   (ss not available, try: netstat -tlnp | grep -E '1883|9001')"

# ── 6. Quick smoke test ───────────────────────────────────────
echo ""
echo "▶  Running smoke test (sub + pub on swarm/telemetry/rover1) …"
# Subscribe for 2 seconds in background
mosquitto_sub -h localhost -t "swarm/telemetry/rover1" -q 1 -C 1 &
SUB_PID=$!
sleep 0.5
# Publish a test message with QoS 1 + retain
mosquitto_pub -h localhost \
    -t "swarm/telemetry/rover1" \
    -q 1 -r \
    -m '{"rover":"rover1","lat":12.9716,"lon":77.5946,"heading":90,"battery":100,"status":"TEST"}'
wait $SUB_PID && echo "   Smoke test PASSED ✓" || echo "   ❌ Smoke test failed"

# ── 7. Done ───────────────────────────────────────────────────
echo ""
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
echo " ✅  Setup complete!"
echo ""
echo "  MQTT   port : 1883  (Python twins, backend)"
echo "  WS     port : 9001  (Browser dashboard)"
echo "  Topics      : swarm/telemetry/rover1"
echo "                swarm/telemetry/rover2"
echo "                swarm/telemetry/rover3"
echo ""
echo "  Test from another machine:"
echo "    mosquitto_sub -h $(hostname -I | awk '{print $1}') \\"
echo "      -t 'swarm/telemetry/+' -q 1 -v"
echo "━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━"
