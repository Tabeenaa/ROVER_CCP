#!/usr/bin/env python3
"""
logger.py — MQTT telemetry logger for ROVER CCP
================================================
Subscribes to swarm/telemetry/# and logs all rover telemetry
to a timestamped CSV file for post-mission analysis.

Output:
    telemetry_log.csv
    Columns: timestamp, rover_id, x, y, col, row, speed, lat, lon, heading, battery, status, events
"""

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning, module="paho")
import json
import csv
import os
import sys
from datetime import datetime

DOCS_DIR  = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "docs")
BROKER_IP = "localhost"
LOG_FILE  = os.path.join(DOCS_DIR, "telemetry_log.csv")

# Open CSV once, write header
csv_file   = open(LOG_FILE, mode="w", newline="", encoding="utf-8")
csv_writer = csv.writer(csv_file)
csv_writer.writerow([
    "timestamp", "rover_id",
    "x", "y",
    "col", "row",
    "speed",
    "lat", "lon",
    "heading",
    "battery", "status",
    "events",
])
csv_file.flush()

def on_connect(client, userdata, flags, rc):
    print(f"Connected to broker (rc={rc})")
    client.subscribe("swarm/telemetry/#", qos=1)
    print(f"Subscribed to swarm/telemetry/# — logging to {LOG_FILE}")

def on_message(client, userdata, msg):
    try:
        data      = json.loads(msg.payload.decode())
        rover_id  = msg.topic.split("/")[-1]
        timestamp = datetime.now().isoformat(timespec="milliseconds")
        grid      = data.get("grid", {})
        pos_m     = data.get("pos_m", {})
        events    = "|".join(data.get("events", []))

        x = pos_m.get("x", grid.get("col", ""))
        y = pos_m.get("y", grid.get("row", ""))

        csv_writer.writerow([
            timestamp,
            rover_id,
            x, y,
            grid.get("col",     ""),
            grid.get("row",     ""),
            data.get("speed",   ""),
            data.get("lat",     ""),
            data.get("lon",     ""),
            data.get("heading", ""),
            data.get("battery", ""),
            data.get("status",  ""),
            events,
        ])
        csv_file.flush()
        print(f"[{timestamp}] {rover_id} — pos=({x},{y}) col={grid.get('col')} row={grid.get('row')} spd={data.get('speed')} [{data.get('status')}]")
    except Exception as exc:
        print(f"Parse error: {exc}")

client = mqtt.Client(CallbackAPIVersion.VERSION1, client_id="rover_logger")
client.on_connect = on_connect
client.on_message = on_message
try:
    client.connect(BROKER_IP, 1883, 60)
except Exception as e:
    print(f"Cannot connect to broker at {BROKER_IP}: {e}")
    sys.exit(1)

print("Logger starting. Press Ctrl+C to stop.")

try:
    client.loop_forever()
except KeyboardInterrupt:
    print("\nStopping logger — closing CSV.")
    csv_file.close()
