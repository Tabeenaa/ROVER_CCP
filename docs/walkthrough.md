# ROVER CCP — Complete System Walkthrough

## What This System Is

A **Cyber-Physical Swarm System** with three rovers operating simultaneously over MQTT:

| Rover | Type | Runs On | Behaviour |
|-------|------|---------|-----------|
| `rover1` | **Physical ESP32 Hardware** | Real robot | Autonomous APF + manual override |
| `rover2` | Digital Twin A | Windows PC / Ubuntu | Full APF physics simulation |
| `rover3` | Digital Twin B | Windows PC / Ubuntu | Full APF physics simulation (heavy chassis) |

All three share a **72m × 48m arena**, avoid each other in real-time via MQTT peer telemetry, and appear live on the dashboard.

---

## System Architecture

```
┌─────────────────────────────────────────────────────────────┐
│                   Mosquitto MQTT Broker                     │
│              localhost:1883 (TCP)  :9001 (WS)               │
└──────────┬────────────────┬───────────────┬─────────────────┘
           │                │               │
  swarm/telemetry/rover1    │    swarm/telemetry/rover2
  swarm/cmd/rover1          │    swarm/telemetry/rover3
           │                │               │
    ┌──────┴──────┐   ┌─────┴──────┐  ┌────┴───────┐
    │  Physical   │   │  Twin1.py  │  │  Twin2.py  │
    │  ESP32      │   │  (rover2)  │  │  (rover3)  │
    │  rover1     │   │  APF nav   │  │  APF nav   │
    │  [4WD+LiPo] │   │  12 kg     │  │  15.5 kg   │
    └──────┬──────┘   └─────┬──────┘  └────┬───────┘
           │                └──────┬────────┘
           │                       │
    ┌──────▼───────────────────────▼────────────────┐
    │           rover_dashboard.html                │
    │    60 FPS LERP  •  LiDAR viz  •  APF halos   │
    └───────────────────────────────────────────────┘
```

---

## 1. Shared-Arena Dynamic Navigation

- **Eliminated Rigid Lanes**: All rovers navigate across the full **72.0m × 48.0m arena** simultaneously.
- **Artificial Potential Fields (APF)**:
  - **Attractive potential** steers each rover toward its dynamic exploration waypoints.
  - **Repulsive potential** pushes rovers away from arena walls ($d_{safe} = 2.5\text{ m}$) and peer rovers ($d_{safe} = 4.0\text{ m}$).
  - **Vortex evasion**: Tangential force vectors prevent symmetric head-on deadlock.
- **Autonomous Waypoint Selection**: When within $1.8–2.0\text{ m}$ of its target, rover picks a new random arena point.

---

## 2. Digital Twin Physics (Twin1.py + Twin2.py)

- **Rigid-Body Dynamics**: Newton-Euler equations with mass, yaw inertia ($I_z$), Coulomb traction ($\mu$), acceleration saturation.
  - `rover2`: $m = 12.0\text{ kg}$, $I_z = 0.45\text{ kg·m}^2$, $\mu = 0.78$
  - `rover3`: $m = 15.5\text{ kg}$, $I_z = 0.60\text{ kg·m}^2$, $\mu = 0.62$ (heavy payload + terrain slip)
- **Simulated 16-Beam Planar LiDAR**: 360° raycasting against arena walls + peer bounding boxes with Gaussian noise.
- **Battery sag model** and **GPS multipath drift** (±2m).

---

## 3. Physical Rover 1 — ESP32 Hardware

### Hardware Components
| Component | Purpose |
|-----------|---------|
| ESP32 DevKit V1 | WiFi + MQTT + APF computation |
| TB6612FNG Motor Driver | Drives 4 gear motors (MOSFET-based, high efficiency) |
| 4WD Chassis (4 motors + wheels) | Physical platform |
| 3S LiPo Battery (11.1V–12.6V) | Powers motors via TB6612FNG VM |
| USB Power Bank | Powers ESP32 via USB port (rover moves freely) |
| HC-SR04 Ultrasonic Sensor | Front obstacle collision prevention (safety stop) |
| Jumper wires + Breadboard | Connections |

---

### Wiring (ESP32 DevKit ↔ TB6612FNG)

```
══════════════════════════════════════════════════════════════════
  CONTROL PINS:
══════════════════════════════════════════════════════════════════
ESP32 GPIO 27 ──► TB6612 AIN1     (Left Motor Direction 1)
ESP32 GPIO 26 ──► TB6612 AIN2     (Left Motor Direction 2)
ESP32 GPIO 14 ──► TB6612 PWMA     (Left Motor Speed / PWM)

ESP32 GPIO 33 ──► TB6612 BIN1     (Right Motor Direction 1)
ESP32 GPIO 32 ──► TB6612 BIN2     (Right Motor Direction 2)
ESP32 GPIO 25 ──► TB6612 PWMB     (Right Motor Speed / PWM)

ESP32 GPIO 18 ──► TB6612 STBY     (Standby: HIGH = Motors Enabled)

══════════════════════════════════════════════════════════════════
  POWER WIRING:
══════════════════════════════════════════════════════════════════
3S LiPo (+)   ──► TB6612 VM       (Motor power rail, 11–12V)
3S LiPo (-)   ──► TB6612 GND      (Battery ground)

ESP32 3.3V    ──► TB6612 VCC      (Logic power 3.3V — matches GPIO logic level)
ESP32 GND     ──► TB6612 GND      (Common ground with LiPo!)

Power Bank    ──► ESP32 Micro-USB (Powers the ESP32 brain independently)

══════════════════════════════════════════════════════════════════
  MOTOR CONNECTIONS:
══════════════════════════════════════════════════════════════════
Left motors  (Front-left + Rear-left in parallel)  ──► AOUT1 / AOUT2
Right motors (Front-right + Rear-right in parallel) ──► BOUT1 / BOUT2
══════════════════════════════════════════════════════════════════
```

> **Why TB6612FNG needs a power bank for ESP32:**  
> The TB6612FNG is a modern MOSFET motor driver with very low voltage drop and high efficiency, but it **does not have a built-in 5V regulator**. `VM` takes battery voltage for the motors, and `VCC` is a logic *input* (not output). By powering the ESP32 via a small power bank strapped to the chassis, your ESP32 runs completely free with clean, isolated power.

---

### HC-SR04 Ultrasonic Sensor Wiring (Safety Layer)

```
HC-SR04 VCC   ──► ESP32 VIN (5V)
HC-SR04 GND   ──► ESP32 GND
HC-SR04 TRIG  ──► ESP32 GPIO 5
HC-SR04 ECHO  ──► ESP32 GPIO 4
```

### Firmware — What It Does Autonomously
The firmware [`esp32_rover1.ino`](file:///d:/ROVER%20CCP/esp32_rover1/esp32_rover1.ino) runs a full APF navigation engine **on the ESP32 itself**:

1. **Connects to WiFi** → connects to **Mosquitto broker** on your PC
2. **Subscribes to `swarm/telemetry/rover2` and `swarm/telemetry/rover3`** — reads peer positions every 200ms
3. **On-board APF loop at 20 Hz**:
   - Computes attractive force toward current waypoint
   - Computes repulsive force from walls + peer positions received via MQTT
   - Converts resultant force to `(linear, angular)` velocity
   - Applies unicycle → differential drive: `vL = v – ω·L/2`, `vR = v + ω·L/2`
   - Drives motors accordingly
4. **Dead-reckoning odometry** updates `(x, y, θ)` at 20 Hz
5. **Publishes to `swarm/telemetry/rover1`** at 5 Hz — same JSON schema as twins
6. **Manual override**: if dashboard joystick sends `swarm/cmd/rover1`, manual control takes over for 3 seconds, then autonomy resumes

---

## 4. Dashboard ([`rover_dashboard.html`](file:///d:/ROVER CCP/rover_dashboard.html))

- **60 FPS LERP rendering** of all three rovers across the 72m × 48m arena
- **rover1 card**: Shows "Awaiting Hardware" until ESP32 connects, then switches to live telemetry
- **LiDAR beam visualization** for rover2 and rover3
- **APF repulsive halos** appear when rovers are avoiding each other
- **Target vectors** show each rover's current waypoint
- **Manual joystick** for rover1 (sends to `swarm/cmd/rover1`)

---

## 5. ROS 2 Humble + Gazebo (Ubuntu)

- **`rover_description/`**: URDF Xacro — differential drive robot with LiDAR + camera + IMU plugins
- **`rover_simulation/`**: Professional 72m × 48m Gazebo arena with pillars, crates, rocks, spotlights, home pads
- **`rover_mqtt_bridge/`**: ROS 2 node bridges `/roverX/odom` and `/roverX/scan` into `swarm/telemetry/roverX` MQTT topics

---

## 🚀 How to Run — Complete Launch Order

### Windows (Instant — no reboot)

```
Step 1: Start Mosquitto broker
──────────────────────────────
PowerShell:
& "C:\Program Files\mosquitto\mosquitto.exe" -c "D:\ROVER CCP\mosquitto\rover_swarm_windows.conf"

Step 2: Launch Digital Twins
──────────────────────────────
PowerShell (new tab):
python "D:\ROVER CCP\launch_swarm.py"

Step 3: Open Dashboard
──────────────────────────────
Double-click rover_dashboard.html in Chrome/Edge

Step 4: Power on ESP32 rover
──────────────────────────────
Connect ESP32 via USB → it auto-connects WiFi + MQTT
→ rover1 card on dashboard turns LIVE  ✅
→ Physical rover starts moving autonomously ✅
→ Twin1 + Twin2 route around rover1 in real-time ✅
```

### Ubuntu 22.04 (Gazebo simulation)

```bash
# In Ubuntu terminal — mount drive first via Files app (click "New Volume")
bash "/media/tabeena/New Volume/ROVER CCP/launch_gazebo.sh"
# Gazebo opens → rover1 (orange) and rover2 (green) appear after ~5s
```

---

## Software File Map

| File | Language | Purpose |
|------|----------|---------|
| [`Twin1.py`](file:///d:/ROVER CCP/Twin1.py) | Python | rover2 digital twin — APF physics loop |
| [`Twin2.py`](file:///d:/ROVER CCP/Twin2.py) | Python | rover3 digital twin — heavy chassis APF |
| [`launch_swarm.py`](file:///d:/ROVER CCP/launch_swarm.py) | Python | Launches both twins in one command |
| [`esp32_rover1/esp32_rover1.ino`](file:///d:/ROVER CCP/esp32_rover1/esp32_rover1.ino) | C++ (Arduino) | Physical rover firmware — full APF on ESP32 |
| [`rover_dashboard.html`](file:///d:/ROVER CCP/rover_dashboard.html) | HTML/JS | 60 FPS mission control dashboard |
| [`mosquitto/rover_swarm_windows.conf`](file:///d:/ROVER CCP/mosquitto/rover_swarm_windows.conf) | Config | Mosquitto broker config (TCP 1883 + WS 9001) |
| [`ros2_rover_ws/`](file:///d:/ROVER CCP/ros2_rover_ws/) | ROS 2 | Gazebo simulation workspace |

---

## MQTT Topic Reference

| Topic | Publisher | Subscribers | Content |
|-------|-----------|-------------|---------|
| `swarm/telemetry/rover1` | ESP32 physical rover | Dashboard, Twin1, Twin2 | Position, speed, battery, heading |
| `swarm/telemetry/rover2` | Twin1.py | Dashboard, ESP32, Twin2 | Position, speed, LiDAR, heading |
| `swarm/telemetry/rover3` | Twin2.py | Dashboard, ESP32, Twin1 | Position, speed, LiDAR, heading |
| `swarm/cmd/rover1` | Dashboard joystick | ESP32 | `{"linear": 0.5, "angular": 0.2}` |

---

## Troubleshooting

| Problem | Fix |
|---------|-----|
| rover1 not appearing on dashboard | Check Mosquitto is running before ESP32 powers on |
| ESP32 won't connect WiFi | Verify SSID/password in .ino, same 2.4GHz network as PC |
| ESP32 can't reach broker | Run `ipconfig` on PC, update MQTT_SERVER in .ino |
| Motors don't spin | Check STBY wired to GPIO 18 and held HIGH |
| Motors spin backwards | Swap AOUT1↔AOUT2 or BOUT1↔BOUT2 wires physically |
| rover1 navigates but doesn't avoid peers | Confirm Twin1/Twin2 are publishing telemetry first |
| Gazebo closes immediately (Ubuntu) | Drive not mounted — click "New Volume" in Files app first |
