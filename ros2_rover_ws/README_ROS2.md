# ROVER CCP — ROS 2 Humble & Gazebo Simulation Workspace

This workspace contains the complete **ROS 2 Humble + Gazebo** rigid-body physics simulation package for ROVER CCP. When running on your **Ubuntu 22.04 LTS** desktop, this package launches an ODE-powered 3D physics arena and bridges live Gazebo telemetry into the Mosquitto MQTT broker.

---

## 📦 Package Structure

- **`rover_description/`**: Contains the URDF Xacro robot model, differential-drive plugin, and 2D planar LiDAR sensor plugin.
- **`rover_simulation/`**: Contains the 72m × 48m Gazebo physics world (`swarm_arena.world`) and the multi-robot launch file (`swarm_gazebo.launch.py`).
- **`rover_mqtt_bridge/`**: Python ROS 2 node bridging `/roverX/odom` and `/roverX/scan` directly into Mosquitto MQTT topics (`swarm/telemetry/roverX`) at 10 Hz.

---

## 🛠️ Build & Run Instructions on Ubuntu 22.04

### Step 1: Install Prerequisites (One-time setup)
Open a terminal in Ubuntu 22.04:
```bash
sudo apt update
sudo apt install -y \
  ros-humble-desktop \
  ros-humble-gazebo-ros-pkgs \
  ros-humble-xacro \
  python3-colcon-common-extensions \
  python3-pip \
  mosquitto mosquitto-clients

pip3 install paho-mqtt
```

### Step 2: Build the Workspace
Navigate to this folder (your Windows drive is automatically mounted under `/media/` or `/mnt/d/`):
```bash
cd "ros2_rover_ws"
colcon build --symlink-install
```

### Step 3: Source & Launch the Simulation
Terminal 1 (Gazebo Simulation):
```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 launch rover_simulation swarm_gazebo.launch.py
```

Terminal 2 (ROS 2 to MQTT Bridge):
```bash
source /opt/ros/humble/setup.bash
source install/setup.bash
ros2 run rover_mqtt_bridge bridge_node
```

### Step 4: Open the Live Dashboard
Open `rover_dashboard.html` in your browser (Chrome/Firefox).
- The web dashboard will display the real Gazebo rovers navigating, scanning with their simulated LiDAR, and publishing telemetry!
- When your physical ESP32 rover connects to the network, both Gazebo rovers and the dashboard will integrate with it seamlessly!
