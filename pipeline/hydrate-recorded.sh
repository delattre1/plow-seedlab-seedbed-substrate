#!/usr/bin/env bash
# Start a product seed through MyPeople, watch its worker or render the recorded session.
set -euo pipefail
DOCKER="${DOCKER:-docker}"
MP="${MP:-mp}"
HERE="$(cd "$(dirname "$0")" && pwd)"
RENDER_KIT="${RENDER_KIT:-$HOME/workspace/seedlab/recorder}"
action=${1:?start|watch|render}
node=${2:?node}
[[ $node =~ ^[a-zA-Z0-9][a-zA-Z0-9_.-]*$ ]] || exit 2
recordings="$HOME/recordings"
cast="$recordings/$node-hydration.cast"
log="$recordings/$node-hydration.log"
done_file="$recordings/$node-hydration.done"

case "$action" in
  start)
    seed=${3:?seed url or path}
    $DOCKER exec "$node" test -f /home/tester/SUBSTRATE_BOOTED.json
    case "$seed" in
      http://*|https://*) $DOCKER exec "$node" curl -fsSL -o /home/tester/product.seed.md -- "$seed" ;;
      *) $DOCKER cp "$seed" "$node:/home/tester/product.seed.md" ;;
    esac
    mkdir -p "$recordings"
    rm -f "$done_file"
    nohup "$BASH" "$0" drive "$node" </dev/null >"$log" 2>&1 &
    pid=$!
    for ((i=0; i<120; i++)); do
      if grep -q '^MyPeople worker ' "$log" && [ -f "$cast" ]; then
        echo "Recording $cast"
        exit 0
      fi
      kill -0 "$pid" 2>/dev/null || { cat "$log" >&2; exit 1; }
      sleep 1
    done
    echo "MyPeople recording did not start. See $log" >&2
    exit 1 ;;
  drive)
    result=0
    DOCKER="$DOCKER" MP="$MP" python3 "$HERE/mp-hydrate.py" "$node" product.seed.md --record "$cast" || result=$?
    if [ -s "$cast" ]; then
      $DOCKER exec "$node" mkdir -p /home/tester/recordings
      $DOCKER cp "$cast" "$node:/home/tester/recordings/$node-hydration.cast"
      $DOCKER exec "$node" touch "/home/tester/recordings/$node-hydration.done"
    else
      result=1
    fi
    echo "$result" > "$done_file"
    exit "$result" ;;
  watch)
    worker=$(awk '/^MyPeople worker /{print $3; exit}' "$log")
    while [ ! -f "$done_file" ]; do "$MP" peek "$worker"; sleep 2; done
    tail -1 "$log"
    exit "$(cat "$done_file")" ;;
  render)
    out=${3:-./recordings/$node-hydration.mp4}
    mkdir -p "$(dirname "$out")" "$recordings"
    if [ ! -s "$cast" ]; then
      $DOCKER cp "$node:/home/tester/recordings/$node-hydration.cast" "$cast"
    fi
    "$RENDER_KIT/render_clip.sh" "$cast" "$out" ;;
  *) echo "usage: $0 {start <node> <seed> | watch <node> | render <node> [out.mp4]}" >&2; exit 2 ;;
esac
