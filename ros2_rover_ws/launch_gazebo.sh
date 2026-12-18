#!/usr/bin/env bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WS_DIR="$SCRIPT_DIR"

if [ ! -f "$WS_DIR/install/setup.bash" ]; then
    echo "Workspace not built yet! Running setup script first..."
    bash "$SCRIPT_DIR/setup_ubuntu.sh"
fi

source /opt/ros/humble/setup.bash
source "$WS_DIR/install/setup.bash"

echo "🚀 Launching 3D Gazebo Swarm Arena..."
ros2 launch rover_simulation swarm_gazebo.launch.py
