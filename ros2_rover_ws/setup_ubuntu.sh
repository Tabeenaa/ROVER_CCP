#!/usr/bin/env bash
# ==============================================================================
# ROVER CCP — One-Click Ubuntu 22.04 Setup & Fix Script
# ==============================================================================

set -e

echo "===================================================================="
echo "🤖  ROVER CCP — Ubuntu 22.04 Environment Setup & Fix Script"
echo "===================================================================="

# 1. Fix broken apt dependencies
echo ""
echo "[Step 1/5] Fixing broken apt dependencies..."
sudo apt --fix-broken install -y || true
sudo dpkg --configure -a || true

# 2. Update repositories
echo ""
echo "[Step 2/5] Updating apt package lists..."
sudo apt update

# 3. Check / Install ROS 2 Humble base
echo ""
echo "[Step 3/5] Checking ROS 2 Humble installation..."
if [ -f "/opt/ros/humble/setup.bash" ]; then
    echo "  ✓ ROS 2 Humble is already installed!"
else
    echo "  → Installing ROS 2 Humble base..."
    sudo apt install -y ros-humble-ros-base
fi

# 4. Install Gazebo, Xacro, Colcon, Mosquitto, and Python packages
echo ""
echo "[Step 4/5] Installing Gazebo simulation, Mosquitto broker & MQTT packages..."
sudo apt install -y \
    ros-humble-gazebo-ros-pkgs \
    ros-humble-xacro \
    ros-humble-robot-state-publisher \
    python3-colcon-common-extensions \
    mosquitto \
    mosquitto-clients \
    python3-paho-mqtt \
    python3-pip

python3 -m pip install paho-mqtt || true

# 5. Locate and build the ROS 2 workspace
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
if [ -d "$SCRIPT_DIR/ros2_rover_ws" ]; then
    WS_DIR="$SCRIPT_DIR/ros2_rover_ws"
elif [ -d "$SCRIPT_DIR/src" ]; then
    WS_DIR="$SCRIPT_DIR"
else
    WS_DIR="$(pwd)"
fi

echo ""
echo "[Step 5/5] Building ROS 2 workspace in $WS_DIR..."
cd "$WS_DIR"
source /opt/ros/humble/setup.bash
# colcon build (without symlinks to avoid NTFS permission restrictions)
colcon build || colcon build --symlink-install
echo "  ✓ Workspace built successfully!"

# Create super convenient shortcuts in user's home directory
cat << 'EOF' > "$HOME/run_gazebo.sh"
#!/usr/bin/env bash
source /opt/ros/humble/setup.bash
EOF
echo "source '$WS_DIR/install/setup.bash'" >> "$HOME/run_gazebo.sh"
echo "ros2 launch rover_simulation swarm_gazebo.launch.py" >> "$HOME/run_gazebo.sh"
chmod +x "$HOME/run_gazebo.sh"

cat << 'EOF' > "$HOME/run_bridge.sh"
#!/usr/bin/env bash
source /opt/ros/humble/setup.bash
EOF
echo "source '$WS_DIR/install/setup.bash'" >> "$HOME/run_bridge.sh"
echo "ros2 run rover_mqtt_bridge bridge_node" >> "$HOME/run_bridge.sh"
chmod +x "$HOME/run_bridge.sh"

echo ""
echo "===================================================================="
echo "🎉  SETUP COMPLETE! Everything is configured and ready to run."
echo "===================================================================="
echo ""
echo "Shortcuts created in your home folder for instant launching:"
echo ""
echo "  [Terminal 1 — Launch 3D Gazebo Simulation]:"
echo "    bash ~/run_gazebo.sh"
echo ""
echo "  [Terminal 2 — Start MQTT Bridge]:"
echo "    bash ~/run_bridge.sh"
echo ""
echo "  [Web Dashboard]:"
echo "    Open rover_dashboard.html in Chrome or Firefox."
echo "===================================================================="
