#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
echo "Starting FlightGear Live Traffic bridge..."
echo "Logs: $(pwd)/bridge.log"
nohup ./run_bridge.sh "$@" >bridge.log 2>&1 &
echo "Started (PID $!). To stop it: kill $!"