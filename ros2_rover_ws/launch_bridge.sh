#!/usr/bin/env bash
SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
WS_DIR="$SCRIPT_DIR"

source /opt/ros/humble/setup.bash
source "$WS_DIR/install/setup.bash"

echo "🌉 Starting ROS 2 <-> Mosquitto MQTT Bridge..."
ros2 run rover_mqtt_bridge bridge_node
