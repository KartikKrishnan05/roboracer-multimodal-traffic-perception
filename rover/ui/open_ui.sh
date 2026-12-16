#!/usr/bin/env bash
# Run on the Mac: start the rover-day page on the car (if needed), tunnel it over SSH, open the browser. Claude, 2026-12-15.
# Usage: rover/ui/open_ui.sh            other car address: CAR=f1tenth@192.168.55.1 rover/ui/open_ui.sh
# The page and every recording keep running on the car if the laptop disconnects; just run this again.
CAR=${CAR:-f1tenth@172.29.0.129}
PORT=8090
ssh "$CAR" '~/kartik/roboracer-multimodal-traffic-perception/rover/ui/start_on_car.sh' || exit 1
pkill -f "ssh -f -N .*-L $PORT:127.0.0.1:$PORT" 2>/dev/null
ssh -f -N -o ExitOnForwardFailure=yes -o ServerAliveInterval=10 -o ServerAliveCountMax=3 -L "$PORT:127.0.0.1:$PORT" "$CAR" || exit 1
open "http://localhost:$PORT"
echo "open http://localhost:$PORT  (tunnel runs in the background; stop it with: pkill -f 'L $PORT:127.0.0.1')"
