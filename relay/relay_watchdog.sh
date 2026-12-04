#!/bin/bash
# Relay watchdog: restart the supervisor if the relay client is not running.
# Silent no-op when healthy. Run every 5 min via cron.
BASE="$HOME/workspace/android-app/relay"
if pgrep -f "relay_client[.]py" > /dev/null; then
  exit 0
fi
# client down: make sure the supervisor is running (it restarts the client).
# Start it detached with setsid: a plain nohup background child can be killed
# with the cron worker's session (proven 19:24:47Z — watchdog logged the
# restart but no supervisor process or log line ever appeared; the setsid
# start at 19:26:01Z is what actually brought the client back).
if ! pgrep -f "relay_supervisor[.]sh" > /dev/null; then
  setsid bash "$BASE/relay_supervisor.sh" >> "$BASE/relay_supervisor.log" 2>&1 < /dev/null &
fi
echo "$(date -u '+%Y-%m-%d %H:%M:%S UTC') relay client down — supervisor restarted" >> "$BASE/relay_watchdog.log"
exit 0
