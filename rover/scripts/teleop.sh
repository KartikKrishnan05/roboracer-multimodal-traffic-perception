#!/usr/bin/env bash
# Keyboard teleop for the car (rover/scripts/keyboard_teleop.py). Claude, 2026-12-09.
# Needs the bring-up running in another terminal (ros2 launch f1tenth_stack bringup_launch_mid360.py).
# Usage (from the Mac):  ssh -t f1tenth@192.168.55.1 '~/kartik/roboracer-multimodal-traffic-perception/rover/scripts/teleop.sh'
#        slower/faster:  ... teleop.sh -p speed:=0.5 -p max_speed:=1.5
set -eo pipefail
source /opt/ros/foxy/setup.bash
source "$HOME/f1tenth_ws/install/setup.bash"     # ackermann_msgs
exec python3 "$(dirname "$0")/keyboard_teleop.py" --ros-args "$@"
