#!/usr/bin/env python3
"""
launch_swarm.py — Unified Launcher for ROVER CCP
=================================================
Launches both digital twins (Twin1.py and Twin2.py) simultaneously
so you don't need multiple terminal windows.
Leaves rover1 ready for the physical ESP32 rover!

Usage:
    python launch_swarm.py
    python launch_swarm.py --all   # includes simulated rover1 if hardware not present
"""

import subprocess
import argparse
import sys
import signal
import os
import time

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
TWIN1 = os.path.join(BASE_DIR, "Twin1.py")
TWIN2 = os.path.join(BASE_DIR, "Twin2.py")

def main():
    parser = argparse.ArgumentParser(description="Launch ROVER CCP swarm digital twins")
    parser.add_argument("--all", action="store_true", help="Also simulate rover1 via rover_twin.py")
    args = parser.parse_args()

    procs = []
    print("=" * 60)
    print("🚀  ROVER CCP — Swarm Physics Simulation Launcher")
    print("=" * 60)
    print("  • rover2 (Twin A) → Shared 72m × 48m Arena (APF Autonomous Navigation)")
    print("  • rover3 (Twin B) → Shared 72m × 48m Arena (Heavy Chassis / APF Navigation)")
    print("  • rover1 (Physical ESP32) → Listening on swarm/telemetry/rover1")
    print("-" * 60)

    # Launch Twin1
    p1 = subprocess.Popen([sys.executable, "-u", TWIN1])
    procs.append(("rover2", p1))
    print(f"  ✓ Twin1 (rover2) launched [PID {p1.pid}]")
    time.sleep(0.4)

    # Launch Twin2
    p2 = subprocess.Popen([sys.executable, "-u", TWIN2])
    procs.append(("rover3", p2))
    print(f"  ✓ Twin2 (rover3) launched [PID {p2.pid}]")

    if args.all:
        twin_generic = os.path.join(BASE_DIR, "rover_twin.py")
        p3 = subprocess.Popen([sys.executable, "-u", twin_generic, "--rover", "rover1", "--broker", "localhost"])
        procs.append(("rover1 (sim)", p3))
        print(f"  ✓ rover1 (simulated) launched [PID {p3.pid}]")

    print("-" * 60)
    print("Swarm simulation running. Open 'dashboard/rover_dashboard.html' in your browser.")
    print("Press Ctrl+C at any time to stop all twins cleanly.\n")

    def shutdown(sig, frame):
        print("\n⛔  Stopping swarm twins cleanly …")
        for name, p in procs:
            try:
                p.terminate()
            except Exception:
                pass
        for name, p in procs:
            try:
                p.wait(timeout=2)
            except Exception:
                pass
        print("All twins stopped.")
        sys.exit(0)

    signal.signal(signal.SIGINT, shutdown)
    signal.signal(signal.SIGTERM, shutdown)

    # Wait for child processes
    for name, p in procs:
        p.wait()

if __name__ == "__main__":
    main()
