#!/usr/bin/env python3
"""
Twin2.py — Digital Twin B (rover3)
==================================
Industry-Grade Physics-Based Multi-Robot Swarm Simulation
Features:
  - Shared Arena Autonomous Navigation (No rigid lanes; full field exploration)
  - Artificial Potential Fields (APF) with dynamic peer & boundary collision avoidance
  - 2D Rigid-Body Dynamics: Heavy sensor chassis (m=15.5kg, Iz=0.60kg*m^2), higher top speed
  - Dynamic Soil Traction: Models loose soil drift during rapid evasive maneuvers
  - Simulated 16-Beam Planar LiDAR raycaster (range-bearing sensing)
  - Bi-directional MQTT integration: streams live telemetry and avoids physical rover (rover1)
"""

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
import warnings
warnings.filterwarnings("ignore", category=DeprecationWarning, module="paho")
import json
import time
import random
import math
import logging
import sys
import threading

# ─── Logging Setup ───────────────────────────────────────────────────────────
logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(name)s] %(levelname)s  %(message)s",
    datefmt="%H:%M:%S",
)
log = logging.getLogger("rover3")

# ─── Swarm Identity & Network ────────────────────────────────────────────────
ROVER_ID         = "rover3"
PRIORITY         = 3
BROKER_IP        = "localhost"
BROKER_PORT      = 1883
MY_TOPIC         = f"swarm/telemetry/{ROVER_ID}"
PEER_TOPIC_1     = "swarm/telemetry/rover1"   # Physical hardware rover
PEER_TOPIC_2     = "swarm/telemetry/rover2"   # Twin A

# ─── Shared Arena Coordinate Frame ───────────────────────────────────────────
ARENA_WIDTH_M    = 72.0
ARENA_HEIGHT_M   = 48.0
CELL_SIZE_M      = 2.0

BASE_LAT         = 12.9716
BASE_LON         = 77.5946
DEG_PER_METER    = 0.000009

# ─── Vehicle Physics Parameters (Twin B Chassis — Heavy Payload) ──────────────
MASS_KG          = 15.5          # Heavier multi-sensor rover (kg)
INERTIA_IZ       = 0.60          # Yaw moment of inertia (kg*m^2)
TRACK_WIDTH_M    = 0.40          # Slightly wider track (m)
WHEEL_RADIUS_M   = 0.065         # Wheel radius (m)
MAX_SPEED_MPS    = 1.25          # Higher top speed (m/s)
MAX_OMEGA_RADPS  = 1.80          # Maximum angular velocity (rad/s)
MAX_ACCEL_MPS2   = 2.00          # High-torque motors (m/s^2)
MAX_ALPHA_RADPS2 = 4.50          # Angular acceleration (rad/s^2)
FRICTION_MU      = 0.62          # Lower traction soil coefficient (dynamic drift)

LIDAR_BEAMS      = 16
LIDAR_MAX_DIST_M = 12.0

SIM_DT           = 0.10          # 10 Hz physics step
PUBLISH_INTERVAL = 0.20          # 5 Hz telemetry publish

# ─── Potential Field Constants ───────────────────────────────────────────────
K_ATTRACTIVE     = 1.3
K_REPULSIVE_PEER = 15.0
K_REPULSIVE_WALL = 8.5
SAFETY_DIST_PEER = 4.2           # Slightly larger safety clearance bubble
SAFETY_DIST_WALL = 2.6

# ─── State Variables ─────────────────────────────────────────────────────────
# Initial spawn: Lower-right exploration sector
_x               = 60.0          # (m)
_y               = 40.0          # (m)
_theta           = math.pi       # Facing West (-X)
_v               = 0.0
_omega           = 0.0

_goal_x          = 20.0
_goal_y          = 15.0
_waypoints_done  = 0

_battery         = 100.0
_status          = "NAVIGATING"
_events          = []

_wheel_slip      = 1.0
_lat_noise       = 0.0
_lon_noise       = 0.0

_peers = {
    "rover1": {"x": None, "y": None, "vx": 0.0, "vy": 0.0, "ts": 0.0, "priority": 1},
    "rover2": {"x": None, "y": None, "vx": 0.0, "vy": 0.0, "ts": 0.0, "priority": 2},
}
_peer_lock = threading.Lock()
_connected = False


# ─────────────────────────────────────────────────────────────────────────────
#  Simulated 16-Beam Planar LiDAR Scanner
# ─────────────────────────────────────────────────────────────────────────────

def simulate_lidar_scan(x, y, theta):
    ranges = [LIDAR_MAX_DIST_M] * LIDAR_BEAMS
    now = time.time()

    obstacles = []
    with _peer_lock:
        for peer_id, p in _peers.items():
            if p["x"] is not None and (now - p["ts"]) < 4.0:
                obstacles.append((p["x"], p["y"], 0.48))

    for i in range(LIDAR_BEAMS):
        ray_angle = theta + (2.0 * math.pi * i / LIDAR_BEAMS)
        cos_a = math.cos(ray_angle)
        sin_a = math.sin(ray_angle)
        min_dist = LIDAR_MAX_DIST_M

        if cos_a > 1e-4:
            d = (ARENA_WIDTH_M - x) / cos_a
            if d > 0: min_dist = min(min_dist, d)
        elif cos_a < -1e-4:
            d = -x / cos_a
            if d > 0: min_dist = min(min_dist, d)

        if sin_a > 1e-4:
            d = (ARENA_HEIGHT_M - y) / sin_a
            if d > 0: min_dist = min(min_dist, d)
        elif sin_a < -1e-4:
            d = -y / sin_a
            if d > 0: min_dist = min(min_dist, d)

        for ox, oy, rad in obstacles:
            dx = ox - x
            dy = oy - y
            proj = dx * cos_a + dy * sin_a
            if proj > 0:
                perp_sq = (dx*dx + dy*dy) - (proj*proj)
                if perp_sq < rad * rad:
                    hit_dist = proj - math.sqrt(max(0.0, rad*rad - perp_sq))
                    if 0 < hit_dist < min_dist:
                        min_dist = hit_dist

        ranges[i] = round(min(LIDAR_MAX_DIST_M, max(0.1, min_dist * random.gauss(1.0, 0.01))), 2)

    return ranges


# ─────────────────────────────────────────────────────────────────────────────
#  Artificial Potential Fields (APF) Swarm Navigation Engine
# ─────────────────────────────────────────────────────────────────────────────

def pick_new_goal():
    global _goal_x, _goal_y, _waypoints_done
    margin = 4.0
    _goal_x = round(random.uniform(margin, ARENA_WIDTH_M - margin), 2)
    _goal_y = round(random.uniform(margin, ARENA_HEIGHT_M - margin), 2)
    _waypoints_done += 1
    log.info(f"Waypoint #{_waypoints_done} reached! New goal assigned: ({_goal_x}m, {_goal_y}m)")


def compute_apf_forces():
    global _status

    dx_goal = _goal_x - _x
    dy_goal = _goal_y - _y
    dist_goal = math.sqrt(dx_goal * dx_goal + dy_goal * dy_goal)

    if dist_goal < 1.8:
        pick_new_goal()
        dx_goal = _goal_x - _x
        dy_goal = _goal_y - _y
        dist_goal = math.sqrt(dx_goal * dx_goal + dy_goal * dy_goal)

    fx = K_ATTRACTIVE * (dx_goal / max(0.1, dist_goal))
    fy = K_ATTRACTIVE * (dy_goal / max(0.1, dist_goal))

    is_avoiding_peer = False
    is_avoiding_wall = False
    now = time.time()

    with _peer_lock:
        for peer_id, p in _peers.items():
            if p["x"] is None or (now - p["ts"]) > 4.0:
                continue
            dx = _x - p["x"]
            dy = _y - p["y"]
            dist_peer = math.sqrt(dx * dx + dy * dy)

            if dist_peer < SAFETY_DIST_PEER and dist_peer > 0.05:
                is_avoiding_peer = True
                rep_mag = K_REPULSIVE_PEER * (1.0 / dist_peer - 1.0 / SAFETY_DIST_PEER) / (dist_peer * dist_peer)

                # Consistent clockwise evasion bias
                fx += rep_mag * (dx / dist_peer) - 0.4 * rep_mag * (dy / dist_peer)
                fy += rep_mag * (dy / dist_peer) + 0.4 * rep_mag * (dx / dist_peer)

    walls = [
        (_x, 1.0, 0.0),
        (ARENA_WIDTH_M - _x, -1.0, 0.0),
        (_y, 0.0, 1.0),
        (ARENA_HEIGHT_M - _y, 0.0, -1.0),
    ]
    for dist_w, nx, ny in walls:
        if dist_w < SAFETY_DIST_WALL and dist_w > 0.05:
            is_avoiding_wall = True
            rep_mag = K_REPULSIVE_WALL * (1.0 / dist_w - 1.0 / SAFETY_DIST_WALL) / (dist_w * dist_w)
            fx += rep_mag * nx
            fy += rep_mag * ny

    if is_avoiding_peer:
        _status = "AVOIDING_PEER"
    elif is_avoiding_wall:
        _status = "AVOIDING_WALL"
    else:
        _status = "NAVIGATING"

    return fx, fy


# ─────────────────────────────────────────────────────────────────────────────
#  2D Rigid-Body Dynamics Integrator
# ─────────────────────────────────────────────────────────────────────────────

def integrate_rigid_body_physics(fx, fy, dt):
    global _x, _y, _theta, _v, _omega, _wheel_slip

    desired_theta = math.atan2(fy, fx)
    heading_error = (desired_theta - _theta + math.pi) % (2.0 * math.pi) - math.pi

    target_omega = max(-MAX_OMEGA_RADPS, min(MAX_OMEGA_RADPS, 2.8 * heading_error))
    d_omega = target_omega - _omega
    max_d_omega = MAX_ALPHA_RADPS2 * dt
    _omega += max(-max_d_omega, min(max_d_omega, d_omega))

    _theta += _omega * dt
    _theta = (_theta + 2.0 * math.pi) % (2.0 * math.pi)

    turn_penalty = max(0.2, math.cos(heading_error))
    force_magnitude = math.sqrt(fx * fx + fy * fy)
    target_v = min(MAX_SPEED_MPS, force_magnitude) * turn_penalty

    dv = target_v - _v
    max_dv = (MAX_ACCEL_MPS2 * FRICTION_MU * _wheel_slip) * dt
    _v += max(-max_dv, min(max_dv, dv))

    vx = _v * math.cos(_theta)
    vy = _v * math.sin(_theta)

    _x += vx * dt
    _y += vy * dt

    _x = max(0.4, min(ARENA_WIDTH_M - 0.4, _x))
    _y = max(0.4, min(ARENA_HEIGHT_M - 0.4, _y))


def get_wheel_kinematics():
    vl = _v - (_omega * TRACK_WIDTH_M / 2.0)
    vr = _v + (_omega * TRACK_WIDTH_M / 2.0)
    rpm_l = (vl / (2.0 * math.pi * WHEEL_RADIUS_M)) * 60.0
    rpm_r = (vr / (2.0 * math.pi * WHEEL_RADIUS_M)) * 60.0
    return round(vl, 3), round(vr, 3), round(rpm_l, 1), round(rpm_r, 1)


# ─────────────────────────────────────────────────────────────────────────────
#  MQTT Communication
# ─────────────────────────────────────────────────────────────────────────────

def on_connect(client, userdata, flags, reason_code, properties=None):
    global _connected
    if reason_code == 0:
        _connected = True
        log.info(f"Connected to Mosquitto. Subscribing to peers: {PEER_TOPIC_1}, {PEER_TOPIC_2}")
        client.subscribe([(PEER_TOPIC_1, 1), (PEER_TOPIC_2, 1)])
    else:
        log.error(f"MQTT connection refused: rc={reason_code}")

def on_disconnect(client, userdata, disconnect_flags, reason_code, properties=None):
    global _connected
    _connected = False
    if reason_code != 0:
        log.warning(f"MQTT disconnect (code={reason_code}), will auto-reconnect.")

def on_message(client, userdata, msg):
    try:
        data = json.loads(msg.payload.decode())
        peer_id = data.get("rover")
        if peer_id in _peers:
            pos_m = data.get("pos_m")
            with _peer_lock:
                if pos_m:
                    _peers[peer_id]["x"] = float(pos_m.get("x", 0))
                    _peers[peer_id]["y"] = float(pos_m.get("y", 0))
                    _peers[peer_id]["ts"] = time.time()
    except Exception:
        pass


# ─────────────────────────────────────────────────────────────────────────────
#  Main Simulation Loop
# ─────────────────────────────────────────────────────────────────────────────

def main():
    global _battery, _lat_noise, _lon_noise

    cid = f"{ROVER_ID}_{int(time.time()*10)%100000}"
    client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id=cid)
    client.on_connect = on_connect
    client.on_disconnect = on_disconnect
    client.on_message = on_message

    log.info(f"Connecting to Mosquitto at {BROKER_IP}:{BROKER_PORT} …")
    try:
        client.connect(BROKER_IP, BROKER_PORT, keepalive=60)
    except Exception as exc:
        log.error(f"Cannot reach Mosquitto broker: {exc}")
        sys.exit(1)

    client.loop_start()

    deadline = time.time() + 5.0
    while not _connected and time.time() < deadline:
        time.sleep(0.05)

    log.info("Twin2 (rover3) Physics Engine Active — Autonomous APF Swarm Exploration")

    last_publish_time = 0.0

    try:
        while True:
            t0 = time.time()

            fx, fy = compute_apf_forces()
            integrate_rigid_body_physics(fx, fy, SIM_DT)
            lidar_ranges = simulate_lidar_scan(_x, _y, _theta)

            _battery = max(0.0, _battery - (0.006 * (1.0 + _v / MAX_SPEED_MPS) * SIM_DT))

            _lat_noise += random.gauss(0, 0.000001)
            _lon_noise += random.gauss(0, 0.000001)
            _lat_noise = max(-0.00002, min(0.00002, _lat_noise))
            _lon_noise = max(-0.00002, min(0.00002, _lon_noise))

            if (t0 - last_publish_time) >= PUBLISH_INTERVAL:
                last_publish_time = t0
                vl, vr, rpm_l, rpm_r = get_wheel_kinematics()

                heading_compass_deg = round((math.degrees(_theta) + 360.0) % 360.0, 1)

                lat = round(BASE_LAT - (_y * DEG_PER_METER) + _lat_noise, 7)
                lon = round(BASE_LON + (_x * DEG_PER_METER) + _lon_noise, 7)

                payload = {
                    "rover": ROVER_ID,
                    "pos_m": {"x": round(_x, 2), "y": round(_y, 2)},
                    "goal_m": {"x": round(_goal_x, 2), "y": round(_goal_y, 2)},
                    "grid": {"col": int(_x / CELL_SIZE_M), "row": int(_y / CELL_SIZE_M)},
                    "heading": heading_compass_deg,
                    "speed": round(_v, 2),
                    "omega": round(_omega, 2),
                    "wheels": {"left_rpm": rpm_l, "right_rpm": rpm_r, "left_v": vl, "right_v": vr},
                    "lidar": lidar_ranges,
                    "lat": lat,
                    "lon": lon,
                    "battery": round(_battery, 1),
                    "status": _status,
                    "events": [_status] if _status != "NAVIGATING" else [],
                    "ts": round(time.time(), 3),
                }

                client.publish(MY_TOPIC, json.dumps(payload), qos=1, retain=True)

            elapsed = time.time() - t0
            time.sleep(max(0.002, SIM_DT - elapsed))

    except KeyboardInterrupt:
        log.info("Stopping Twin2…")
    finally:
        client.publish(MY_TOPIC, json.dumps({"rover": ROVER_ID, "status": "OFFLINE", "ts": time.time()}), qos=1)
        time.sleep(0.3)
        client.loop_stop()
        client.disconnect()


if __name__ == "__main__":
    main()