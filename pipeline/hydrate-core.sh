#!/usr/bin/env bash
# ============================================================================
# hydrate-core.sh — the FROM-SEED core hydrate driver (the missing HYDRATE_DRIVER).
#
# Drives a REAL blind from-seed hydrate of the mypeople CORE seed on an already-spun,
# AUTHED bare node (inner-base:clean + a mounted leased Claude auth volume — NO human
# auth). A MyPeople worker reads mypeople.seed.md, runs every §12 Step, runs
# its OWN §14 ## Verify (§15 J-jury + browser a-Q + Nightwatch), and prints
# SEED_RESULT=DONE. This driver captures the real result + per-gate pass/fail.
#
# It does NOT lease/spin (that is spin.sh's job, on the substrate host where the bank
# lease dir lives). Give it a node that is already up + authed:
#   spin.sh:  GOLDEN_IMAGE=inner-base:clean SPIN_CMD='sleep infinity' bin/spin.sh 1 core
#   then:     hydrate-core.sh <NODE> <SEED_PATH> <OUTDIR>
#
# Auth is proven up front (MyPeople metadata check). TS_AUTHKEY comes from the env/SUBSTRATE_ENV
# (headless tailscale — never device login). Standalone mode (no UPSTREAM_*) = a complete
# self-sufficient node, the real user's fresh-from-zero install (seed §10).
# ============================================================================
set -uo pipefail
NODE="${1:?usage: hydrate-core.sh <node> <seed.md> <outdir>}"
SEED="${2:?seed path}"
OUTDIR="${3:?outdir}"
DOCKER="${DOCKER:-docker}"
HYDRATE_TIMEOUT="${HYDRATE_TIMEOUT:-2700}"   # 45m — a full runtime build + §15 jury
mkdir -p "$OUTDIR"; OUTDIR="$(cd "$OUTDIR" && pwd)"
dex(){ $DOCKER exec "$NODE" bash -lc "$1"; }

emit(){ echo "[hydrate-core $(date +%T)] $*"; }

# ── 0. preconditions: node up + claude AUTHED (mounted volume, no login) ──────
$DOCKER inspect "$NODE" >/dev/null 2>&1 || { echo "FATAL: node $NODE not found"; exit 1; }
HERE="$(cd "$(dirname "$0")" && pwd)"
AUTHCHECK="${INSTALL_DIR:-$HOME/.local/share/mypeople}/bin/authcheck.py"
if $DOCKER exec -i "$NODE" python3 -I - --check < "$AUTHCHECK"; then
  emit "MyPeople confirmed the node login"
else
  emit "WARN: node login unconfirmed. MyPeople runs the installer on the coordinator."
fi
dex 'command -v python3 >/dev/null || { echo NO_PYTHON3; exit 1; }' || { echo "FATAL: no python3 in base"; exit 1; }

# ── 1. deliver the CORE seed (bootstrap: no queue yet, so docker cp — NOT the
#      Rule-12 over-queue path, which only applies to product seeds on a live node) ─
$DOCKER cp "$SEED" "$NODE:/home/tester/mypeople.seed.md"
dex 'sudo chown tester:tester /home/tester/mypeople.seed.md 2>/dev/null; true'
emit "seed delivered ($(wc -l <"$SEED") lines) -> /home/tester/mypeople.seed.md"

# The coordinator can reach the container before the guest has a MyPeople installation.
SEED_RESULT=FAILED
if DOCKER="$DOCKER" python3 "$HERE/mp-hydrate.py" "$NODE" mypeople.seed.md --timeout "$HYDRATE_TIMEOUT" \
   | tee "$OUTDIR/hydrate-transcript.txt"; then
  SEED_RESULT=DONE
else
  reason=$(grep '^BLOCKED_REASON=' "$OUTDIR/hydrate-transcript.txt" | tail -1)
  SEED_RESULT="${reason:-FAILED}"
fi
emit "hydrate ended: $SEED_RESULT"

# ── 4. INDEPENDENT re-verify (Rule 15): re-run the seed's OWN generated harness ──
# The seed generates verify.sh (§14) → §15 J-jury + browser a-Q + Nightwatch. Re-run it
# fresh and capture per-gate PASS/FAIL (exit code = truth).
VERIFY_RC="";
if dex 'test -x $HOME/mypeople/verify/verify.sh || test -f $HOME/mypeople/verify/verify.sh'; then
  dex 'cd $HOME/mypeople/verify && bash verify.sh 2>&1' > "$OUTDIR/verify-independent.log" 2>&1; VERIFY_RC=$?
elif dex 'test -f $HOME/mypeople/verify/verify.py'; then
  dex 'cd $HOME/mypeople/verify && python3 verify.py 2>&1' > "$OUTDIR/verify-independent.log" 2>&1; VERIFY_RC=$?
else
  echo "NO_VERIFY_HARNESS (seed did not generate ~/mypeople/verify)" > "$OUTDIR/verify-independent.log"; VERIFY_RC=127
fi
emit "independent verify exit=$VERIFY_RC (log: verify-independent.log)"

# ── 5. per-gate extraction (J-jury lines) + RESULT.json ──────────────────────
python3 - "$OUTDIR" "$NODE" "$SEED_RESULT" "$VERIFY_RC" <<'PY'
import json, os, re, sys
outdir, node, seed_result, vrc = sys.argv[1:5]
log = ""
p = os.path.join(outdir, "verify-independent.log")
if os.path.exists(p): log = open(p, errors="replace").read()
# Gate lines look like "JNN ... PASS/FAIL" or "✓/✗ Jxx" or "GATES: 1=1 2=0 ..." — capture broadly.
gates = {}
for m in re.finditer(r'\b(J\d{1,2}[a-z]?)\b[^\n]*?\b(PASS|FAIL|OK|ok|✓|✗)\b', log):
    v = m.group(2)
    gates[m.group(1)] = "PASS" if v in ("PASS","OK","ok","✓") else "FAIL"
for m in re.finditer(r'(\d+)=(\d)', log):   # GATES: 1=1 2=0 style
    gates.setdefault("g"+m.group(1), "PASS" if m.group(2)=="1" else "FAIL")
passed = sum(1 for v in gates.values() if v=="PASS")
failed = sum(1 for v in gates.values() if v=="FAIL")
res = {
  "node": node,
  "seed": "mypeople.seed.md",
  "seed_result": seed_result or "TIMEOUT",
  "independent_verify_exit": int(vrc) if str(vrc).lstrip("-").isdigit() else vrc,
  "gates_passed": passed, "gates_failed": failed,
  "gates_failing": sorted([k for k,v in gates.items() if v=="FAIL"]),
  "gates": gates,
  "verdict": "PASS" if (seed_result=="DONE" and str(vrc)=="0" and failed==0) else "FAIL",
}
json.dump(res, open(os.path.join(outdir,"RESULT.json"),"w"), indent=2)
print(json.dumps(res, indent=2))
sys.exit(0 if res["verdict"]=="PASS" else 1)
PY
