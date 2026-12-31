#!/usr/bin/env python3
"""Give a queue client one V2 task list, as the central queue-server does, and exit 0 only when it handles the task.

USAGE:  python3 queue-client-v2-check.py /home/tester/mypeople/bin/queue-client.py
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

VERB = "v2-check"            # no client knows it, so nothing runs; a client that reads the task names it in its answer
tasks, answers, answered = [{"task_id": "t1", "type": VERB, "payload": {}}], [], threading.Event()


class Queue(BaseHTTPRequestHandler):
    def reply(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        self.reply([tasks.pop()] if self.path.startswith("/task/poll") and tasks else [])

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if self.path.startswith("/task/result"):
            answers.append(json.loads(body))
            answered.set()
        self.reply({"ok": True})

    def log_message(self, *a):
        pass


srv = ThreadingHTTPServer(("127.0.0.1", 0), Queue)
threading.Thread(target=srv.serve_forever, daemon=True).start()
with tempfile.TemporaryDirectory() as home:
    conf = {"QUEUE_URL": "http://127.0.0.1:%d" % srv.server_port, "QUEUE_SECRET": "v2-check", "HOST_ID": "v2-check", "INSTALL_DIR": home}
    os.makedirs(home + "/.config/mypeople")
    with open(home + "/.config/mypeople/queue.env", "w") as f:
        f.writelines("%s=%s\n" % kv for kv in conf.items())
    client = subprocess.Popen([sys.executable, "-u", sys.argv[1]], env=dict(os.environ, HOME=home, **conf),
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    answered.wait(30)
    client.kill()
    said = client.communicate()[0].decode(errors="replace")
if any(a.get("task_id") == "t1" and VERB in str(a.get("result")) for a in answers):
    print("queue-client-v2-check: it handles a V2 task list")
    sys.exit(0)
print("BLOCKED_REASON=queue_client_not_v2 (answers: %s)\n%s" % (answers, said[-1500:]), file=sys.stderr)
sys.exit(1)
