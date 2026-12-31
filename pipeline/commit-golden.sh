#!/usr/bin/env bash
# commit-golden.sh NODE TAG — make the image of a ready node. TAG moves to it only when scan-image.py finds no key in it.
set -euo pipefail
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
DOCKER="${DOCKER:-docker}"
NODE="$1" TAG="$2"

# Each container writes all of these for itself when it boots: its ready files, the queue secret, the tkmx key and its
# identity in our network. A ready file in the image would call each container ready before it has booted.
$DOCKER exec -u root "$NODE" sh -c 'pkill -x tailscaled; cd /home/tester && rm -rf SUBSTRATE_READY.json SUBSTRATE_BOOTED.json \
  .config/mypeople/queue.env .config/tkmx/.env tkmx-client/.env mypeople/run/tailscale-state'
ID="$($DOCKER commit --change 'ENTRYPOINT ["/usr/local/bin/seedbed-golden-boot"]' "$NODE")"
"$HERE/scan-image.py" "$ID"
$DOCKER tag "$ID" "$TAG"
