#!/usr/bin/env bash
# Start the rover-day page server on the car in a detached screen "ui" (does nothing if it already runs). Claude, 2026-12-15.
# Usage (on the car): rover/ui/start_on_car.sh          restart: rover/ui/start_on_car.sh restart
SESSION=${SESSION:-$(date +%F)}
DIR="$(cd "$(dirname "$0")" && pwd)"
ROVER_ROOT=${ROVER_ROOT:-$HOME/kartik/rover}   # e.g. ROVER_ROOT=$HOME/rover_local = Jetson NVMe instead of the stick
LOG="$ROVER_ROOT/$SESSION/logs/ui.log"
mkdir -p "$(dirname "$LOG")"
running() { screen -ls | grep -qE '[0-9]+\.ui[[:space:]]'; }
if [ "${1:-}" = restart ] && running; then
  screen -S ui -X stuff $'\003'; sleep 2; screen -S ui -X quit >/dev/null 2>&1; sleep 1
fi
if running; then echo "ui already running"; exit 0; fi
screen -dmS ui bash -c "source /opt/ros/foxy/setup.bash && source \$HOME/f1tenth_ws_3dlidar/install/setup.bash && source \$HOME/f1tenth_ws/install/setup.bash && SESSION=$SESSION ROVER_ROOT='$ROVER_ROOT' python3 '$DIR/server.py' 2>&1 | tee -a '$LOG'"
for _ in $(seq 30); do
  sleep 0.5
  python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8090/api/status', timeout=2)" 2>/dev/null && { echo "ui up"; exit 0; }
done
echo "ui did not start, see $LOG:"; tail -20 "$LOG"; exit 1
