"""Offline check against a fake Buffer: python3 tests/test_post.py"""
import datetime as dt, json, os, shutil, subprocess, sys, tempfile, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
posts, DEAD = [], set()
class H(BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        self.send_response(404 if self.path in DEAD else 200); self.end_headers(); self.wfile.write(b"x")
    def do_POST(self):
        b = json.loads(self.rfile.read(int(self.headers["Content-Length"]))); q, v = b["query"], b["variables"]
        if "organizations" in q: d = {"account": {"organizations": [{"id": "o", "name": "x"}]}}
        elif "channels(" in q: d = {"channels": [{"id": "c", "name": "auraloraliving", "service": "pinterest"}]}
        elif "PinterestMetadata" in q: d = {"channel": {"metadata": {"boards": [{"serviceId": "b%d" % i, "name": n} for i, n in enumerate(BOARDS)]}}}
        elif "posts(" in q: d = {"posts": {"edges": [{"node": p} for p in posts if p["status"] == "scheduled"]}}
        else:
            i = v["i"]
            if sum(p["status"] == "scheduled" for p in posts) >= 10: d = {"createPost": {"__typename": "LimitReachedError", "message": "limit"}}
            else:
                posts.append({"id": "p%d" % len(posts), "text": i["text"], "dueAt": i["dueAt"], "status": "scheduled", "input": i}); d = {"createPost": {"__typename": "PostActionSuccess", "post": {"id": posts[-1]["id"], "dueAt": i["dueAt"]}}}
        self.send_response(200); self.end_headers(); self.wfile.write(json.dumps({"data": d}).encode())
s = HTTPServer(("127.0.0.1", 0), H); threading.Thread(target=s.serve_forever, daemon=True).start(); U = "http://127.0.0.1:%d" % s.server_port
T = tempfile.mkdtemp(); shutil.copy(ROOT + "/post.py", T); Q = json.load(open(ROOT + "/queue.json")); BOARDS = sorted({p["board"] for p in Q})
for p in Q: p["image"] = U + "/img/" + p["id"]; p["link"] = U + "/page/" + p["id"]
json.dump(Q, open(T + "/queue.json", "w"))
def run(t, **e):
    for p in posts:
        if p["status"] == "scheduled" and dt.datetime.fromisoformat(p["dueAt"].replace("Z", "+00:00")) <= t: p["status"] = "sent"
    return subprocess.run([sys.executable, T + "/post.py"], capture_output=True, text=True, env={**os.environ, "no_proxy": "*", "BUFFER_API_URL": U, "BUFFER_API_KEY": "k", "PAUSE": "0", "FAKE_NOW": t.isoformat(), **e})
D = lambda *a: dt.datetime(*a, tzinfo=dt.timezone.utc)
assert "missing" in run(D(2026, 12, 16), BUFFER_API_KEY="").stderr
r = run(D(2026, 12, 16, 12)); assert r.returncode == 0 and not posts, r                      # nothing before START
r = run(D(2026, 12, 22, 5, 17), DRY_RUN="true"); assert not posts and "DRY RUN" in r.stdout, r
r = run(D(2026, 12, 22, 5, 17), MAX_NEW="1"); assert len(posts) == 1, r
os.remove(T + "/state.json"); run(D(2026, 12, 22, 5, 18), MAX_NEW="1"); assert len({p["text"] for p in posts}) == len(posts) == 2  # lost state: no duplicate
DEAD.add("/page/" + Q[5]["id"])
t = D(2026, 12, 22, 11, 17)
while t < D(2027, 1, 6):
    r = run(t); assert r.returncode == 0, (r.stdout, r.stderr); assert sum(p["status"] == "scheduled" for p in posts) <= 10; t += dt.timedelta(hours=6)
assert len(posts) == 59 and len({p["text"] for p in posts}) == 59 and Q[5]["description"] not in {p["text"] for p in posts}
days = {}
for p in posts: days.setdefault((dt.datetime.fromisoformat(p["dueAt"].replace("Z", "+00:00")) - dt.timedelta(hours=5)).date(), []).append(p)
n = [len(days[d]) for d in sorted(days)]; assert n[:-1] == [6] * (len(n) - 1) and len({p["dueAt"] for p in posts}) == 59, n
i = posts[0]["input"]; assert i["metadata"]["pinterest"]["title"] == Q[0]["title"] and i["assets"][0]["image"]["metadata"]["altText"]
print("all checks passed:", len(posts), "Pins,", n, "per New York day")
