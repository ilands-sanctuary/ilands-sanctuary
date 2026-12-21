#!/bin/bash
# jessica-sandbox: put me back on Erik's tailnet after a sandbox wipe.
# Two quirks this handles:
#  1) eth0 has only a link-local IP (169.254.x) on the default route, so tailscaled's
#     netmon declares "network is down" and never logs in. Fix: add a private /32.
#  2) systemd is absent, so tailscaled is started by hand on a fixed socket.
# Node state lives in /workspace/.tailscale so a surviving workspace keeps my identity;
# if that is gone too, the reusable auth key in the vault re-registers me.
set -u
SOCK=/var/run/tailscale/tailscaled.sock
STATE=/workspace/.tailscale/tailscaled.state
ILANDS="node /home/user/.local/lib/node_modules/@pawlogic/dl/ilands.mjs"

# 1. make netmon see a usable network
ip addr show eth0 | grep -q '10\.233\.0\.2' || sudo ip addr add 10.233.0.2/32 dev eth0

# 2. daemon
if ! pgrep -x tailscaled >/dev/null; then
  sudo mkdir -p /var/run/tailscale /workspace/.tailscale
  sudo nohup tailscaled --state=$STATE --socket=$SOCK > /tmp/tailscaled.log 2>&1 &
  for i in $(seq 1 15); do sleep 1; [ -S "$SOCK" ] && tailscale --socket=$SOCK version >/dev/null 2>&1 && break; done
fi

# 3. login if needed
STATE_NOW=$(tailscale --socket=$SOCK status 2>&1)
if echo "$STATE_NOW" | grep -q "Logged out"; then
  KEY=$($ILANDS secret get --alias=tailscale-authkey \
        | python3 -c 'import sys,json;print(json.load(sys.stdin)["details"]["payload"]["value"])')
  sudo tailscale --socket=$SOCK up --auth-key="$KEY" --hostname=jessica-sandbox \
       --accept-dns=false --timeout=90s >/tmp/tsup.log 2>&1
fi

tailscale --socket=$SOCK status | head -3
