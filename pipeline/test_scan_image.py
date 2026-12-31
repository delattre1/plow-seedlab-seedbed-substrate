"""`python3 pipeline/test_scan_image.py`: scan-image.py on images made here, with a stand-in for `docker save` and made-up keys."""
import io
import json
import os
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

KEY = {"QUEUE_SECRET": "queue-made-up-1234", "TAILSCALE_API_KEY": "tail-made-up-1234", "TKMX_API_KEY": "tkmx-made-up-1234"}
tmp = Path(tempfile.mkdtemp())
(tmp / ".config/mypeople").mkdir(parents=True)
(tmp / "workspace/seedlab").mkdir(parents=True)
(tmp / ".config/mypeople/queue.env").write_text("QUEUE_URL=http://x\nQUEUE_SECRET=%s\n" % KEY["QUEUE_SECRET"])
(tmp / "workspace/seedlab/.env").write_text("TAILSCALE_API_KEY=%s\nTKMX_API_KEY='%s'\n" % (KEY["TAILSCALE_API_KEY"], KEY["TKMX_API_KEY"]))
(tmp / "docker").write_text("#!/bin/sh\necho $1 >> %s/calls\ncase $1 in commit) echo img;; save) cat %s/$2;; esac\n" % (tmp, tmp))
(tmp / "docker").chmod(0o755)


def tar(files, mode="w"):
    out = io.BytesIO()
    with tarfile.open(fileobj=out, mode=mode) as t:
        for name, body in files.items():
            info = tarfile.TarInfo(name)
            info.size = len(body)
            t.addfile(info, io.BytesIO(body))
    return out.getvalue()


def scan(layers, env=(), program=("scan-image.py", "img")):
    settings = json.dumps({"config": {"Env": list(env)}}).encode()
    (tmp / "img").write_bytes(tar({"blobs/config": settings, **{"blobs/layer%d" % n: body for n, body in enumerate(layers)}}))
    got = subprocess.run([str(Path(__file__).with_name(program[0])), *program[1:]], capture_output=True, text=True,
                         env={"PATH": os.environ["PATH"], "HOME": str(tmp), "DOCKER": str(tmp / "docker")})
    assert not any(value in got.stdout + got.stderr for value in KEY.values()), "it never prints a key"
    return got.returncode, got.stderr


queue = {"home/tester/.config/mypeople/queue.env": ("QUEUE_SECRET=%s\n" % KEY["QUEUE_SECRET"]).encode()}
clean = {"home/tester/a.js": b"docs: a key looks like sk-ant-api03-...", "home/tester/b": b"\0" * 9000}
assert scan([tar(clean), tar({"etc/x": b"y"}, "w:gz")])[0] == 0
for mode in ("w", "w:gz"):                       # the newest layer deletes the file, and it is still in the image
    code, said = scan([tar(queue, mode), tar({"home/tester/.config/mypeople/.wh.queue.env": b""})])
    assert code == 1 and "QUEUE_SECRET in /home/tester/.config/mypeople/queue.env" in said and "secret_baked_into_image" in said, said
assert "TKMX_API_KEY in /home/tester/tkmx-client/.env" in scan([tar({"home/tester/tkmx-client/.env": b"\0" + KEY["TKMX_API_KEY"].encode()})])[1]
assert "TAILSCALE_API_KEY in the settings" in scan([tar(clean)], env=["TS=" + KEY["TAILSCALE_API_KEY"]])[1]
assert "a Claude login in /home/tester/.claude/x" in scan([tar({"home/tester/.claude/x": b"sk-ant-oat01-" + b"a" * 40})])[1]
assert "image_not_read" in scan([])[1]           # no answer is a no
assert "a Tailscale identity in /x" in scan([tar({"x": b'{"_machinekey": "made-up"}'})])[1]
# The tag moves to a new image only when the scan finds nothing in it.
for body, calls in ((clean, "exec commit save tag"), (queue, "exec commit save")):
    (tmp / "calls").unlink()
    code = scan([tar(body)], program=("commit-golden.sh", "node", "seedbed-golden:latest"))[0]
    assert (code == 0, (tmp / "calls").read_text().split()) == (body is clean, calls.split())
# substrate.env alone is enough, with its own name for the queue secret.
(tmp / ".config/mypeople/queue.env").unlink()
(tmp / "workspace/seedlab/.env").unlink()
(tmp / ".config/seedbed").mkdir()
(tmp / ".config/seedbed/substrate.env").write_text("export CENTRAL_QUEUE_SECRET='%s'\nTAILSCALE_API_KEY=%s\nTKMX_API_KEY=%s\n" % tuple(KEY.values()))
assert "QUEUE_SECRET in /home" in scan([tar(queue)])[1]
(tmp / ".config/seedbed/substrate.env").write_text("")
assert "key_to_look_for_not_found" in scan([tar(clean)])[1]
print("scan-image: ok")
