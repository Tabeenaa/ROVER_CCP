from setuptools import setup

package_name = 'rover_mqtt_bridge'

setup(
    name=package_name,
    version='1.0.0',
    packages=[package_name],
    data_files=[
        # ament_index marker — MUST point to the resource marker file, not package.xml
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        # Install package.xml into share/<package_name>/
        ('share/' + package_name, ['package.xml']),
    ],
    install_requires=['setuptools', 'paho-mqtt'],
    zip_safe=True,
    maintainer='ROVER CCP Team',
    maintainer_email='student@roverccp.org',
    description='ROS 2 to Mosquitto MQTT bidirectional telemetry bridge node',
    license='Apache-2.0',
    tests_require=['pytest'],
    entry_points={
        'console_scripts': [
            'bridge_node = rover_mqtt_bridge.bridge_node:main',
        ],
    },
)
