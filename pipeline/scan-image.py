#!/usr/bin/env python3
"""scan-image.py IMAGE: refuse an image that carries one of our keys, before it leaves this host.

It looks for the keys themselves, as the files of this host have them (config.env.example names these files), and for
Claude and Tailscale logins and a node's identity in our network by their form. It reads every layer and the settings of the image: a file that a later layer
deletes is still in it. It prints where a key lies, never the key. No answer is a no."""
import io
import os
import re
import shlex
import subprocess
import sys
import tarfile
from pathlib import Path

KEYS = "QUEUE_SECRET", "TAILSCALE_API_KEY", "TKMX_API_KEY"
FILES = os.environ.get("SUBSTRATE_ENV") or "~/.config/seedbed/substrate.env", "~/.config/mypeople/queue.env", "~/workspace/seedlab/.env"
FORMS = {"a Claude login": rb"sk-ant-[a-z]+\d\d-[\w-]{20}", "a Tailscale key": rb"tskey-(?:auth|api)-\w{8}",
         "a Tailscale identity": rb'"_machinekey"\s*:'}


def wanted():
    look = {name: re.compile(form) for name, form in FORMS.items()}
    text = "\n".join(path.read_text() for path in map(Path, map(os.path.expanduser, FILES)) if path.exists())
    for name in KEYS:
        values = set(re.findall(rf"^(?:export )?(?:CENTRAL_)?{name}=[\"']?([^\"'\s]{{8,}})", text, re.M))
        if not values:
            sys.exit(f"BLOCKED_REASON=key_to_look_for_not_found ({name} in {', '.join(FILES)})")
        look[name] = re.compile(b"|".join(re.escape(value).encode() for value in values))
    return look


def scan(image, look):
    found, layers = set(), 0
    save = subprocess.Popen([*shlex.split(os.environ.get("DOCKER") or "docker"), "save", image], stdout=subprocess.PIPE)
    with tarfile.open(fileobj=save.stdout, mode="r|") as saved:
        for part in saved:
            if not part.isfile():
                continue
            data = io.BufferedReader(saved.extractfile(part), 1 << 16)
            head = data.peek(512)
            packed = {b"\x1f\x8b": "gz", b"\x28\xb5": "zst"}.get(head[:2])
            if packed or head[257:262] == b"ustar":
                layers += 1
                with tarfile.open(fileobj=data, mode="r|" + (packed or "")) as layer:
                    files = ((f.name, layer.extractfile(f).read()) for f in layer if f.isfile())
                    found |= {f"{key} in /{name}" for name, body in files for key, form in look.items() if form.search(body)}
            else:
                body = data.read()
                found |= {f"{key} in the settings of the image" for key, form in look.items() if form.search(body)}
    if save.wait() or not layers:
        sys.exit("BLOCKED_REASON=image_not_read")
    return sorted(found)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    if found := scan(sys.argv[1], wanted()):
        print("\n".join(found), file=sys.stderr)
        sys.exit("BLOCKED_REASON=secret_baked_into_image")
    print(f"[scan] no key of ours in any layer of {sys.argv[1]}")
