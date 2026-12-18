# ROVER CCP — Cyber-Physical Multi-Rover Swarm & Digital Twin Platform

![ESP32](https://img.shields.io/badge/Hardware-ESP32%20DevKit%20V1-blue)
![Python](https://img.shields.io/badge/Digital%20Twins-Python%203.10%2B-yellow)
![ROS 2](https://img.shields.io/badge/ROS%202-Humble%20%2B%20Gazebo-22314E)
![MQTT](https://img.shields.io/badge/Telemetry-Mosquitto%20MQTT-660066)
![License](https://img.shields.io/badge/License-MIT-green)

**ROVER CCP** is a multi-agent **Cyber-Physical System (CPS)** integrating **one physical ESP32 hardware rover** (`rover1`) and **two physics-based Digital Twins** (`rover2`, `rover3`) operating concurrently over a local **Mosquitto MQTT Broker** with a **60 FPS real-time WebSocket command dashboard** and an optional **ROS 2 Humble + Gazebo Classic 11** 3D simulation workspace.

All three agents share a **72 m × 48 m arena**, perform decentralized **Artificial Potential Field (APF)** collision avoidance using live peer telemetry, and stream 16-beam LiDAR, odometry, battery, and GPS telemetry in real time.

---

## System Architecture

```text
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
    │  [4WD+LiPo] │   │  12.0 kg   │  │  15.5 kg   │
    └──────┬──────┘   └─────┬──────┘  └────┬───────┘
           │                └──────┬───────┘
           │                       │
    ┌──────▼───────────────────────▼────────────────┐
    │       dashboard/rover_dashboard.html          │
    │    60 FPS LERP  •  LiDAR viz  •  APF halos    │
    └───────────────────────────────────────────────┘
```

> **ROS 2 + Gazebo Mode**: On Ubuntu 22.04, `ros2_rover_ws` replaces `Twin1.py` / `Twin2.py` with full 3D rigid-body Gazebo rovers (`rover2` and `rover3`) bridged to the exact same Mosquitto topics via `rover_mqtt_bridge`.

---

## Repository Structure

```text
ROVER-CCP/
├── firmware/
│   └── esp32_rover1/
│       └── esp32_rover1.ino       # ESP32 + TB6612FNG + HC-SR04 MQTT firmware (rover1)
├── simulation/
│   ├── launch_swarm.py            # Unified launcher for Twin1 & Twin2 (+ optional --all)
│   ├── Twin1.py                   # Digital Twin A (rover2: 12.0 kg, APF + 16-beam LiDAR)
│   ├── Twin2.py                   # Digital Twin B (rover3: 15.5 kg, heavy chassis + slip)
│   └── rover_twin.py              # CLI-configurable generic rover twin
├── dashboard/
│   └── rover_dashboard.html       # 60 FPS real-time HTML5/WebSocket command centre
├── mosquitto/
│   ├── install_mosquitto.sh       # Linux Mosquitto setup helper
│   ├── rover_swarm.conf           # Linux broker config (TCP 1883 + WS 9001)
│   └── rover_swarm_windows.conf   # Windows broker config (TCP 1883 + WS 9001)
├── ros2_rover_ws/                 # ROS 2 Humble + Gazebo Classic 11 workspace
│   ├── README_ROS2.md             # Ubuntu 22.04 ROS 2 build & launch guide
│   ├── setup_ubuntu.sh            # One-click Ubuntu dependency & colcon setup
│   ├── launch_gazebo.sh           # Launch 3D Gazebo arena with rover2 & rover3
│   ├── launch_bridge.sh           # Start ROS 2 <-> Mosquitto MQTT bridge node
│   └── src/
│       ├── rover_description/     # URDF/Xacro differential-drive + LiDAR + IMU + Camera
│       ├── rover_simulation/      # 72m x 48m Gazebo world & multi-rover launch file
│       └── rover_mqtt_bridge/     # 10 Hz ROS 2 <-> MQTT telemetry bridge
├── scripts/
│   ├── logger.py                  # Subscribes to swarm/telemetry/# -> docs/telemetry_log.csv
│   ├── plot_trajectory.py         # Generates docs/trajectory_plot.png from CSV logs
│   ├── export_report.py           # Exports Markdown report to DOCX
│   └── generate_html_report.py    # Exports Markdown report to styled HTML
├── docs/
│   ├── walkthrough.md             # Full system walkthrough & ESP32 wiring diagram
│   ├── Project_Report_ROVER_CCP.md
│   ├── Project_Report_ROVER_CCP.html
│   └── trajectory_plot.png        # Sample multi-rover survey trajectory plot
├── requirements.txt
└── LICENSE
```

---

## Quick Start (Python Digital Twins + Dashboard)

### 1. Install Python Dependencies
```bash
pip install -r requirements.txt
```

### 2. Start the Mosquitto MQTT Broker
Mosquitto must listen on **TCP `1883`** and **WebSockets `9001`**:

**Windows (PowerShell):**
```powershell
& "C:\Program Files\mosquitto\mosquitto.exe" -c ".\mosquitto\rover_swarm_windows.conf"
```

**Ubuntu / Linux:**
```bash
mosquitto -c ./mosquitto/rover_swarm.conf
```

### 3. Launch the Digital Twins
```bash
python simulation/launch_swarm.py
```
*Use `python simulation/launch_swarm.py --all` to also simulate `rover1` when physical ESP32 hardware is not connected.*

### 4. Open the Live Dashboard
Open [`dashboard/rover_dashboard.html`](dashboard/rover_dashboard.html) in Chrome, Edge, or Firefox:
- Connects automatically to `ws://localhost:9001`
- Renders 60 FPS continuous sub-cell kinematic motion, 16-beam LiDAR cones, and APF safety halos
- Displays `rover1` as *Awaiting Hardware* until the physical ESP32 connects

---

## Physical Hardware (`rover1` — ESP32)

- **Controller**: ESP32 DevKit V1 (WiFi + MQTT + onboard APF & safety stop)
- **Motor Driver**: TB6612FNG dual MOSFET H-bridge driving a 4WD chassis
- **Safety Sensor**: HC-SR04 ultrasonic rangefinder
- **Firmware**: [`firmware/esp32_rover1/esp32_rover1.ino`](firmware/esp32_rover1/esp32_rover1.ino)
- **Wiring & Setup Guide**: See [`docs/walkthrough.md`](docs/walkthrough.md)

---

## ROS 2 Humble + Gazebo Simulation (`ros2_rover_ws`)

For full 3D rigid-body physics in Gazebo Classic 11 on **Ubuntu 22.04 LTS**:

```bash
cd ros2_rover_ws
bash setup_ubuntu.sh
```

Then in two terminals:
```bash
# Terminal 1: Launch 3D Gazebo Arena (spawns rover2 & rover3)
bash ros2_rover_ws/launch_gazebo.sh

# Terminal 2: Start ROS 2 <-> Mosquitto MQTT Bridge
bash ros2_rover_ws/launch_bridge.sh
```

See [`ros2_rover_ws/README_ROS2.md`](ros2_rover_ws/README_ROS2.md) for full details.

---

## Telemetry Logging & Trajectory Plotting

Record live MQTT telemetry and generate 2D trajectory plots:
```bash
# Log live swarm telemetry to docs/telemetry_log.csv
python scripts/logger.py

# Plot multi-rover trajectories -> docs/trajectory_plot.png
python scripts/plot_trajectory.py
```

![Swarm Trajectory Plot](docs/trajectory_plot.png)

---

## Physics & Navigation Highlights

- **Artificial Potential Fields (APF)**: Attractive waypoint force + repulsive wall ($d_{\text{safe}} = 2.5\text{ m}$) and peer ($d_{\text{safe}} = 4.0\text{ m}$) forces + tangential vortex evasion to prevent head-on deadlocks.
- **Rigid-Body Dynamics**: Newton-Euler motion with mass ($12.0\text{ kg}$ / $15.5\text{ kg}$), yaw inertia $I_z$, Coulomb traction $\mu$, and terrain slip patches.
- **16-Beam Planar LiDAR**: 360° raycasting against arena walls and peer bounding boxes with Gaussian sensor noise.
- **Realistic Degradation**: Li-ion battery voltage sag and bounded $\pm 2\text{ m}$ civilian GPS multipath drift.

---

## License

This project is licensed under the [MIT License](LICENSE).
