#!/usr/bin/env python3
# =============================================================================
# ROVER CCP — Swarm Gazebo Launch File
# Uses Python xacro module directly — bypasses ALL shell/path-space issues
# ROS 2 Humble + Gazebo Classic 11
# =============================================================================

import os
import xacro

from ament_index_python.packages import get_package_share_directory

from launch import LaunchDescription
from launch.actions import (
    IncludeLaunchDescription,
    TimerAction,
    LogInfo,
    OpaqueFunction,
)
from launch.launch_description_sources import PythonLaunchDescriptionSource
from launch_ros.actions import Node


def spawn_rovers(context, *args, **kwargs):
    """
    Runs inside the launch system — uses Python xacro.process_file() so there
    is NO shell command and NO path-quoting problem with spaces in the path.
    """
    pkg_rover_desc = get_package_share_directory('rover_description')
    xacro_file     = os.path.join(pkg_rover_desc, 'urdf', 'rover.urdf.xacro')

    # ── Rover 2 — Orange (Digital Twin A) ────────────────────────────────
    r2_doc = xacro.process_file(
        xacro_file,
        mappings={
            'rover_name': 'rover2',
            'chassis_r':  '0.95',
            'chassis_g':  '0.40',
            'chassis_b':  '0.05',
        }
    )
    r2_urdf = r2_doc.toxml()

    rsp_r2 = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        namespace='rover2',
        name='rsp_rover2',
        parameters=[{'robot_description': r2_urdf, 'use_sim_time': True}],
        output='screen',
    )

    spawn_r2 = Node(
        package='gazebo_ros',
        executable='spawn_entity.py',
        name='spawn_rover2',
        arguments=[
            '-entity', 'rover2',
            '-topic', '/rover2/robot_description',
            '-x', '8.0', '-y', '8.0', '-z', '0.12',
            '-Y', '0.0',
        ],
        output='screen',
    )

    # ── Rover 3 — Green (Digital Twin B) ─────────────────────────────────
    r3_doc = xacro.process_file(
        xacro_file,
        mappings={
            'rover_name': 'rover3',
            'chassis_r':  '0.10',
            'chassis_g':  '0.80',
            'chassis_b':  '0.25',
        }
    )
    r3_urdf = r3_doc.toxml()

    rsp_r3 = Node(
        package='robot_state_publisher',
        executable='robot_state_publisher',
        namespace='rover3',
        name='rsp_rover3',
        parameters=[{'robot_description': r3_urdf, 'use_sim_time': True}],
        output='screen',
    )

    spawn_r3 = Node(
        package='gazebo_ros',
        executable='spawn_entity.py',
        name='spawn_rover3',
        arguments=[
            '-entity', 'rover3',
            '-topic', '/rover3/robot_description',
            '-x', '64.0', '-y', '40.0', '-z', '0.12',
            '-Y', '3.1415',
        ],
        output='screen',
    )

    # Delay spawning so Gazebo is fully ready before we try to insert models
    return [
        TimerAction(
            period=5.0,
            actions=[
                LogInfo(msg='[ROVER CCP] Spawning Rover 2 (Digital Twin A) at (8, 8)...'),
                rsp_r2,
                spawn_r2,
            ],
        ),
        TimerAction(
            period=7.0,
            actions=[
                LogInfo(msg='[ROVER CCP] Spawning Rover 3 (Digital Twin B) at (64, 40)...'),
                rsp_r3,
                spawn_r3,
            ],
        ),
    ]


def generate_launch_description():

    pkg_gazebo_ros = get_package_share_directory('gazebo_ros')
    pkg_rover_sim  = get_package_share_directory('rover_simulation')

    world_file = os.path.join(pkg_rover_sim, 'worlds', 'swarm_arena.world')

    # ── Start Gazebo ─────────────────────────────────────────────────────
    gazebo = IncludeLaunchDescription(
        PythonLaunchDescriptionSource(
            os.path.join(pkg_gazebo_ros, 'launch', 'gazebo.launch.py')
        ),
        launch_arguments={
            'world':   world_file,
            'verbose': 'false',
            'pause':   'false',
        }.items(),
    )

    return LaunchDescription([
        LogInfo(msg='[ROVER CCP] Launching Swarm Arena — stand by...'),
        gazebo,
        OpaqueFunction(function=spawn_rovers),
    ])
