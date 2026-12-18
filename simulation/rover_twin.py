#!/usr/bin/env python3
"""
rover_twin.py — Digital Twin for ROVER CCP
==========================================
Simulates a single rover executing a boustrophedon ("lawnmower") sweep
pattern over a defined grid area, publishing live telemetry to the
Mosquitto broker via MQTT with QoS 1 and retain=True.

Usage (run one per rover):
    python rover_twin.py --rover rover1
    python rover_twin.py --rover rover2
    python rover_twin.py --rover rover3

Or use launch_swarm.py to start all three at once.
"""

import paho.mqtt.client as mqtt
import json
import time
import math
import argparse
import sys
import logging

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s  %(message)s",
    datefmt="%H:%M:%S",
)

# ─────────────────────────────────────────────
#  GRID / MAP CONFIGURATION
# ─────────────────────────────────────────────
# Real GPS coordinates of the top-left corner of the survey area.
# Each rover covers a vertical "lane" of this area.
BASE_LAT   = 12.9716    # Bengaluru — change to your field's coordinates
BASE_LON   = 77.5946

# How far each lat/lon step represents (in degrees)
# 0.00009 ≈ 10 metres; 0.0001 ≈ 11 metres
STEP_LAT   = 0.00009    # northing step between rows  (~10 m)
STEP_LON   = 0.00009    # easting step between columns (~10 m)

GRID_COLS  = 12         # columns per rover lane (how wide the sweep is)
GRID_ROWS  = 999        # rows — effectively infinite; loop resets at max

PUBLISH_INTERVAL = 1.0  # seconds between publishes

# ─────────────────────────────────────────────
#  ROVER LANE OFFSETS
# Each rover starts at a different column offset so the three
# lanes tile side-by-side without overlap.
# ─────────────────────────────────────────────
ROVER_OFFSETS = {
    "rover1": {"col_offset": 0,            "start_row": 0,  "battery_drain": 0.03},
    "rover2": {"col_offset": GRID_COLS,    "start_row": 0,  "battery_drain": 0.025},
    "rover3": {"col_offset": GRID_COLS*2,  "start_row": 0,  "battery_drain": 0.035},
}


class BoustrophedonNavigator:
    """
    Generates the boustrophedon (lawnmower) sweep pattern.

    Pattern visualised (12 columns, arrow shows travel direction):

      Row 0: → → → → → → → → → → → →
      Row 1: ← ← ← ← ← ← ← ← ← ← ← ←
      Row 2: → → → → → → → → → → → →
      ...

    Headings (compass degrees, 0 = North, clockwise):
      Moving east  (+lon) : 90°
      Moving west  (-lon) : 270°
      Stepping south(-lat): 180°
    """

    def __init__(self, col_offset: int, start_row: int):
        self.col        = 0             # current column index within this rover's lane
        self.row        = start_row     # current row index
        self.direction  = 1            # +1 = east, -1 = west
        self.col_offset = col_offset    # lane offset from BASE_LON
        self._stepping_down = False     # True during the 1-tick south step

    def step(self) -> dict:
        """
        Advance one step and return the current grid position + heading.
        Returns a dict: { col, row, heading_deg }
        """
        if self._stepping_down:
            # We just completed a row — move south one row
            self.row += 1
            if self.row >= GRID_ROWS:
                self.row = 0   # loop back to top for continuous demo
            self._stepping_down = False
            return {"col": self.col, "row": self.row, "heading_deg": 180}

        # Normal lateral movement
        self.col += self.direction
        at_east_wall = (self.col >= GRID_COLS - 1) and self.direction == 1
        at_west_wall = (self.col <= 0)              and self.direction == -1

        if at_east_wall or at_west_wall:
            self.direction *= -1        # reverse for next row
            self._stepping_down = True  # trigger south step on next tick
            heading = 90 if (self.col + 1) < GRID_COLS else 270
        else:
            heading = 90 if self.direction == 1 else 270

        return {"col": self.col, "row": self.row, "heading_deg": heading}

    def to_gps(self) -> tuple[float, float]:
        """Convert current grid position to GPS coordinates."""
        lat = BASE_LAT - (self.row * STEP_LAT)           # south = decreasing lat
        lon = BASE_LON + ((self.col + self.col_offset) * STEP_LON)
        return round(lat, 7), round(lon, 7)


class RoverTwin:
    """
    Digital twin that navigates, publishes MQTT telemetry, and handles
    broker reconnection transparently.
    """

    def __init__(self, rover_id: str, broker_ip: str, broker_port: int = 1883):
        self.rover_id   = rover_id
        self.broker_ip  = broker_ip
        self.broker_port = broker_port
        self.topic      = f"swarm/telemetry/{rover_id}"
        self.log        = logging.getLogger(rover_id)

        cfg = ROVER_OFFSETS[rover_id]
        self.nav        = BoustrophedonNavigator(cfg["col_offset"], cfg["start_row"])
        self.battery    = 100.0
        self.drain_rate = cfg["battery_drain"]   # % per publish tick
        self.status     = "SWEEPING"
        self._connected = False

        self.client = mqtt.Client(client_id=rover_id, clean_session=False)
        self.client.on_connect    = self._on_connect
        self.client.on_disconnect = self._on_disconnect

    def _on_connect(self, client, userdata, flags, rc):
        codes = {
            0: "Connected ✓",
            1: "Bad protocol version",
            2: "Rejected client ID",
            3: "Server unavailable",
            4: "Bad credentials",
            5: "Not authorised",
        }
        msg = codes.get(rc, f"Unknown rc={rc}")
        if rc == 0:
            self._connected = True
            self.log.info(f"Broker @ {self.broker_ip}:{self.broker_port} — {msg}")
        else:
            self.log.error(f"Connection failed: {msg}")

    def _on_disconnect(self, client, userdata, rc):
        self._connected = False
        if rc != 0:
            self.log.warning("Unexpected disconnect — will auto-reconnect")

    def _update_status(self):
        if self.battery <= 10:
            self.status = "LOW_BATTERY"
        elif self.battery <= 0:
            self.status = "OFFLINE"
            self.battery = 0
        else:
            self.status = "SWEEPING"

    def _build_payload(self, pos: dict) -> str:
        lat, lon = self.nav.to_gps()
        return json.dumps({
            "rover"    : self.rover_id,
            "lat"      : lat,
            "lon"      : lon,
            "heading"  : pos["heading_deg"],
            "grid"     : {"col": pos["col"], "row": pos["row"]},
            "battery"  : round(self.battery, 1),
            "status"   : self.status,
            "ts"       : round(time.time(), 3),
        })

    def run(self):
        self.log.info(f"Connecting to {self.broker_ip}:{self.broker_port} …")
        try:
            self.client.connect(self.broker_ip, self.broker_port, keepalive=60)
        except Exception as e:
            self.log.error(f"Cannot reach broker: {e}")
            sys.exit(1)

        self.client.loop_start()

        # Wait for connection handshake
        deadline = time.time() + 5
        while not self._connected and time.time() < deadline:
            time.sleep(0.1)

        if not self._connected:
            self.log.error("Timed out waiting for broker connection")
            sys.exit(1)

        self.log.info(f"Publishing to '{self.topic}' every {PUBLISH_INTERVAL}s "
                      f"(QoS=1, retain=True)")

        try:
            while True:
                # Advance one step along the boustrophedon path
                pos = self.nav.step()

                # Update battery and status
                self.battery = max(0, self.battery - self.drain_rate)
                self._update_status()

                payload = self._build_payload(pos)

                result = self.client.publish(
                    topic   = self.topic,
                    payload = payload,
                    qos     = 1,       # at-least-once delivery
                    retain  = True,    # broker stores last message for late joiners
                )
                result.wait_for_publish()   # block until broker ACKs (QoS 1)

                self.log.info(
                    f"col={pos['col']:02d} row={pos['row']:03d} "
                    f"hdg={pos['heading_deg']:3d}° "
                    f"bat={self.battery:.1f}% "
                    f"[{self.status}]"
                )

                time.sleep(PUBLISH_INTERVAL)

        except KeyboardInterrupt:
            self.log.info("Stopped by user.")
        finally:
            # Publish OFFLINE status as final retained message so
            # the dashboard shows the rover went offline gracefully.
            self.client.publish(
                self.topic,
                json.dumps({
                    "rover" : self.rover_id,
                    "status": "OFFLINE",
                    "ts"    : round(time.time(), 3),
                }),
                qos=1,
                retain=True,
            )
            time.sleep(0.5)
            self.client.loop_stop()
            self.client.disconnect()
            self.log.info("Disconnected cleanly.")


# ─────────────────────────────────────────────
#  ENTRY POINT
# ─────────────────────────────────────────────
if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="ROVER CCP Digital Twin")
    parser.add_argument(
        "--rover",
        required=True,
        choices=["rover1", "rover2", "rover3"],
        help="Which rover to simulate",
    )
    parser.add_argument(
        "--broker",
        default="roverpi.local",
        help="Broker hostname or IP (default: roverpi.local)",
    )
    parser.add_argument(
        "--port",
        type=int,
        default=1883,
        help="Broker MQTT port (default: 1883)",
    )
    args = parser.parse_args()

    twin = RoverTwin(args.rover, args.broker, args.port)
    twin.run()
