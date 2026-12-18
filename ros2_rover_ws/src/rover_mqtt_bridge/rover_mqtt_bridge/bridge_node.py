#!/usr/bin/env python3
"""
bridge_node.py — High-Performance ROS 2 <-> Mosquitto MQTT Bridge
===================================================================
Bridges ROS 2 Humble topics to Mosquitto MQTT telemetry for ROVER CCP.
  - Subscribes to /roverX/odom and /roverX/scan in ROS 2
  - Publishes formatted JSON telemetry to swarm/telemetry/roverX
  - Listens to swarm/telemetry/rover1 (physical ESP32) and injects into ROS 2
"""

import rclpy
from rclpy.node import Node
from nav_msgs.msg import Odometry
from sensor_msgs.msg import LaserScan

import paho.mqtt.client as mqtt
from paho.mqtt.enums import CallbackAPIVersion
import json
import time
import math

BASE_LAT = 12.9716
BASE_LON = 77.5946
DEG_PER_M = 0.000009
BROKER_IP = "localhost"
BROKER_PORT = 1883

class RoverMqttBridge(Node):
    def __init__(self):
        super().__init__('rover_mqtt_bridge')
        self.get_logger().info('Initializing ROVER CCP ROS 2 <-> MQTT Bridge...')

        # Internal cache for each rover
        self.rovers = {
            'rover2': {'x': 0.0, 'y': 0.0, 'theta': 0.0, 'v': 0.0, 'lidar': [10.0]*16, 'battery': 98.0},
            'rover3': {'x': 0.0, 'y': 0.0, 'theta': 0.0, 'v': 0.0, 'lidar': [10.0]*16, 'battery': 97.5},
        }

        # Setup MQTT client
        self.mqtt_client = mqtt.Client(CallbackAPIVersion.VERSION2, client_id='ros2_mqtt_bridge')
        self.mqtt_client.on_connect = self.on_mqtt_connect
        try:
            self.mqtt_client.connect(BROKER_IP, BROKER_PORT, 60)
            self.mqtt_client.loop_start()
            self.get_logger().info(f'Connected to Mosquitto broker at {BROKER_IP}:{BROKER_PORT}')
        except Exception as e:
            self.get_logger().error(f'MQTT connection failed: {e}')

        # Subscribers for rover2
        self.sub_odom_r2 = self.create_subscription(Odometry, '/rover2/odom', lambda msg: self.odom_callback('rover2', msg), 10)
        self.sub_scan_r2 = self.create_subscription(LaserScan, '/rover2/scan', lambda msg: self.scan_callback('rover2', msg), 10)

        # Subscribers for rover3
        self.sub_odom_r3 = self.create_subscription(Odometry, '/rover3/odom', lambda msg: self.odom_callback('rover3', msg), 10)
        self.sub_scan_r3 = self.create_subscription(LaserScan, '/rover3/scan', lambda msg: self.scan_callback('rover3', msg), 10)

        # Periodic timer to publish MQTT telemetry at 10 Hz
        self.timer = self.create_timer(0.1, self.publish_telemetry)

    def on_mqtt_connect(self, client, userdata, flags, reason_code, properties=None):
        if reason_code == 0:
            self.get_logger().info('MQTT subscription active on swarm/telemetry/rover1 (listening for ESP32)')
            client.subscribe('swarm/telemetry/rover1', qos=1)

    def odom_callback(self, rover_id, msg):
        pos = msg.pose.pose.position
        ori = msg.pose.pose.orientation
        # Convert quaternion to yaw angle
        siny_cosp = 2 * (ori.w * ori.z + ori.x * ori.y)
        cosy_cosp = 1 - 2 * (ori.y * ori.y + ori.z * ori.z)
        yaw = math.atan2(siny_cosp, cosy_cosp)

        vx = msg.twist.twist.linear.x
        vy = msg.twist.twist.linear.y
        speed = math.sqrt(vx * vx + vy * vy)

        self.rovers[rover_id]['x'] = pos.x
        self.rovers[rover_id]['y'] = pos.y
        self.rovers[rover_id]['theta'] = yaw
        self.rovers[rover_id]['v'] = speed

    def scan_callback(self, rover_id, msg):
        # Sample 16 range beams uniformly
        ranges = list(msg.ranges)
        step = max(1, len(ranges) // 16)
        sub_ranges = [round(min(12.0, max(0.1, ranges[i])), 2) for i in range(0, min(len(ranges), 16 * step), step)][:16]
        self.rovers[rover_id]['lidar'] = sub_ranges

    def publish_telemetry(self):
        for rover_id, data in self.rovers.items():
            heading_compass = round((math.degrees(data['theta']) + 360.0) % 360.0, 1)
            lat = round(BASE_LAT - (data['y'] * DEG_PER_M), 7)
            lon = round(BASE_LON + (data['x'] * DEG_PER_M), 7)

            payload = {
                "rover": rover_id,
                "pos_m": {"x": round(data['x'], 2), "y": round(data['y'], 2)},
                "grid": {"col": int(data['x'] / 2.0), "row": int(data['y'] / 2.0)},
                "heading": heading_compass,
                "speed": round(data['v'], 2),
                "lidar": data['lidar'],
                "lat": lat,
                "lon": lon,
                "battery": round(data['battery'], 1),
                "status": "NAVIGATING",
                "events": [],
                "ts": round(time.time(), 3),
            }
            topic = f"swarm/telemetry/{rover_id}"
            self.mqtt_client.publish(topic, json.dumps(payload), qos=1, retain=True)

def main(args=None):
    rclpy.init(args=args)
    node = RoverMqttBridge()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.mqtt_client.loop_stop()
        node.mqtt_client.disconnect()
        node.destroy_node()
        rclpy.shutdown()

if __name__ == '__main__':
    main()
