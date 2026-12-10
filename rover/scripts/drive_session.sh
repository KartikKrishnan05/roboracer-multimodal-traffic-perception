#!/usr/bin/env bash
# One command for a recording drive: camera bridge + checks + bag. Claude, 2026-12-09. ROS 2 Foxy on the car.
# Usage:  SESSION=2026-12-15 rover/scripts/drive_session.sh <label> [seconds] [profile]
#           label    e.g. drive1_clockwise      seconds  optional auto-stop      profile  drive (default) | static | lidar | sync | calib
#         rover/scripts/drive_session.sh check    only start the camera if needed and check all topics, no bag
#         rover/scripts/drive_session.sh stop     stop the camera bridge
# What it does:
#   1. warns if the car clock is wrong (it resets to 2024 at boot) and SESSION is not set
#   2. starts the camera bridge (MJPEG on) in a detached screen "oak" if /oak/rgb/camera_info is missing; log in $SESSION_DIR/logs/oak.log
#   3. checks that LiDAR, camera, IMUs and car topics publish (rates over 3 s); LiDAR needs the bring-up
#      (driving) or the sensor-only launch (ros2 launch livox_ros_driver2 msg_MID360_launch.py) in another terminal
#   4. runs record.sh <profile> <label> [seconds]  (Ctrl-C once to stop, wait for "DONE")
# The camera keeps running after the bag (next drive starts faster). Stop it with "drive_session.sh stop".
SESSION_SET=${SESSION:+1}
source /opt/ros/foxy/setup.bash        # before set -u (ROS setup files use unset variables)
[ -f "$HOME/f1tenth_ws/install/setup.bash" ] && source "$HOME/f1tenth_ws/install/setup.bash"
set -uo pipefail
source "$(dirname "$0")/common.sh"
[ $# -ge 1 ] || { sed -n '2,14p' "$0"; exit 1; }
label=$1; secs=${2:-}; profile=${3:-drive}
SCRIPTS="$ROVER_DIR/scripts"

if [ "$label" = stop ]; then
  screen -S oak -X stuff $'\003' >/dev/null 2>&1; sleep 3; screen -S oak -X quit >/dev/null 2>&1
  echo "camera bridge stopped"; exit 0
fi

# 1. clock
if [ "$(date +%Y)" -lt 2026 ]; then
  echo "WARNING: car clock says $(date). Bag timestamps will be wrong."
  echo "  Fix from the Mac: ssh -t f1tenth@192.168.55.1 \"sudo date -s '\$(date '+%Y-%m-%d %H:%M:%S')'\""
  [ -n "${SESSION_SET:-}" ] || { echo "  (SESSION is $SESSION)"; read -r -t 15 -p "  continue anyway? [y/N] " a; [ "$a" = y ] || exit 1; }
fi

# 2. camera bridge
if ! ros2 topic list | grep -qx "$RGB_INFO_TOPIC"; then
  log "starting camera bridge in screen 'oak' (MJPEG=true)"
  screen -dmS oak bash -c "SESSION=$SESSION MJPEG=true '$SCRIPTS/oak.sh' 2>&1 | tee -a '$SESSION_DIR/logs/oak.log'"
  for _ in $(seq 30); do sleep 1; ros2 topic list | grep -qx "$RGB_INFO_TOPIC" && break; done
  ros2 topic list | grep -qx "$RGB_INFO_TOPIC" || { echo "camera did not come up, see $SESSION_DIR/logs/oak.log"; tail -20 "$SESSION_DIR/logs/oak.log"; exit 1; }
  sleep 3   # first frames
fi

# 3. topic check (rates measured in one python process, 3 s)
python3 - "$LIDAR_TOPIC" "$RGB_COMPRESSED_TOPIC" "$LEFT_TOPIC" "$DEPTH_TOPIC" "$OAK_IMU_TOPIC" "$LIDAR_IMU_TOPIC" \
          "$ODOM_TOPIC" "${CAR_IMU_TOPIC:-}" <<'EOF'
import sys, time, rclpy
from rclpy.node import Node
from rclpy.qos import qos_profile_sensor_data
from rosidl_runtime_py.utilities import get_message
rclpy.init(); n = Node("drive_session_check")
time.sleep(1.0)
types = dict(n.get_topic_names_and_types())
want = [t for t in sys.argv[1:] if t]
count = {t: 0 for t in want}
for t in want:
    if t in types:
        n.create_subscription(get_message(types[t][0]), t, lambda m, t=t: count.__setitem__(t, count[t] + 1), qos_profile_sensor_data)
end = time.time() + 3.0
while time.time() < end:
    rclpy.spin_once(n, timeout_sec=0.1)
bad = 0
for t in want:
    hz = count[t] / 3.0
    state = "missing" if t not in types else ("NO DATA" if hz == 0 else "ok")
    bad += state != "ok"
    print(f"  {t:36s} {hz:6.1f} Hz  {state}")
print("all topics ok" if not bad else f"{bad} topic(s) not ok (LiDAR/odom need the bring-up running)")
EOF
[ "$label" = check ] && exit 0

# 4. record
exec "$SCRIPTS/record.sh" "$profile" "$label" $secs
