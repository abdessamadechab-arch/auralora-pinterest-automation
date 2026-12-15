"""Keeps the AURALORA Pinterest queue in Buffer filled, 6 Pins a day.

Runs on GitHub Actions. Needs one secret: BUFFER_API_KEY.
queue.json  = Pins in publishing order      state.json = what was already handed to Buffer
"""
import datetime as dt, json, os, sys, time, urllib.error, urllib.request

API = os.environ.get("BUFFER_API_URL", "https://api.buffer.com")
KEY = os.environ.get("BUFFER_API_KEY", "").strip()
DRY = os.environ.get("DRY_RUN", "").lower() in ("1", "true", "yes")
LIMIT = int(os.environ.get("MAX_NEW") or 10)      # Pins created per run at most
CHANNEL = "auraloraliving"
START = dt.datetime(2026, 12, 22, 14, tzinfo=dt.timezone.utc)   # first slot after the Pins already set in Pinterest
SLOTS = [0, 2, 14, 17, 20, 22]                    # UTC hours = 7pm 9pm 9am 12pm 3pm 5pm in New York (winter)
HORIZON = dt.timedelta(hours=30)                  # fill a little more than one day ahead
BUFFER_FREE_LIMIT = 10                            # scheduled posts per channel on the free plan
HERE = os.path.dirname(os.path.abspath(__file__))
UA = {"User-Agent": "auralora-pinterest-automation"}


def now():
    f = os.environ.get("FAKE_NOW")
    return dt.datetime.fromisoformat(f) if f else dt.datetime.now(dt.timezone.utc)


def gql(query, variables=None):
    body = json.dumps({"query": query, "variables": variables or {}}).encode()
    req = urllib.request.Request(API, body, {**UA, "Content-Type": "application/json", "Authorization": f"Bearer {KEY}"})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            out = json.load(r)
    except urllib.error.HTTPError as e:
        if e.code == 401:
            sys.exit("Buffer refused the key (401). Check the BUFFER_API_KEY secret.")
        sys.exit(f"Buffer error {e.code}: {e.read()[:300]!r}")
    if out.get("errors"):
        sys.exit("Buffer error: " + json.dumps(out["errors"])[:600])
    return out["data"]


def status(url):
    """HTTP status of a public page or image; 0 when it cannot be reached."""
    try:
        with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
    except Exception:
        return 0


def iso(d):
    return d.astimezone(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%S.000Z")


def parse(s):
    return dt.datetime.fromisoformat(s.replace("Z", "+00:00"))


def free_slots(t, used):
    first = max(t + dt.timedelta(minutes=10), START)
    day, out = first.replace(hour=0, minute=0, second=0, microsecond=0), []
    while day <= t + HORIZON:
        for h in SLOTS:
            s = day + dt.timedelta(hours=h)
            if first <= s <= t + HORIZON and s not in used:
                out.append(s)
        day += dt.timedelta(days=1)
    return out


def connect():
    for org in gql("query { account { organizations { id name } } }")["account"]["organizations"]:
        chans = gql("query($o: OrganizationId!) { channels(input: {organizationId: $o}) { id name service } }", {"o": org["id"]})["channels"]
        for c in chans:
            if c["service"] == "pinterest" and c["name"].lower() == CHANNEL:
                return org["id"], c["id"]
    sys.exit(f"Pinterest channel {CHANNEL} is not connected in Buffer.")


def main():
    if not KEY:
        sys.exit("BUFFER_API_KEY is missing. Add it in Settings > Secrets and variables > Actions.")
    queue = json.load(open(f"{HERE}/queue.json", encoding="utf-8"))
    path = f"{HERE}/state.json"
    state = json.load(open(path, encoding="utf-8")) if os.path.exists(path) else {}
    org, chan = connect()
    meta = gql("query($c: ChannelId!) { channel(input: {id: $c}) { metadata { ... on PinterestMetadata { boards { serviceId name } } } } }", {"c": chan})
    boards = {b["name"]: b["serviceId"] for b in meta["channel"]["metadata"]["boards"]}
    missing = {p["board"] for p in queue} - set(boards)
    if missing:
        sys.exit("Boards Buffer does not see: " + ", ".join(sorted(missing)) + "  ||  Boards Buffer sees: " + ", ".join(sorted(boards)))

    got = gql("""query($o: OrganizationId!, $c: [ChannelId!]) { posts(first: 50, input: {organizationId: $o,
        filter: {status: [scheduled], channelIds: $c}, sort: [{field: dueAt, direction: asc}]}) { edges { node { id text dueAt } } } }""",
              {"o": org, "c": [chan]})["posts"]["edges"]
    live = [e["node"] for e in got]

    # A run that stopped after Buffer accepted a Pin: record it instead of sending it twice.
    for p in queue:
        if p["id"] not in state:
            for n in live:
                if n["text"] == p["description"]:
                    state[p["id"]] = {"post": n["id"], "due": n["dueAt"]}

    t = now()
    used = {parse(s["due"]).replace(microsecond=0) for s in state.values()} | {parse(n["dueAt"]).replace(microsecond=0) for n in live if n["dueAt"]}
    slots = free_slots(t, used)[: max(0, min(LIMIT, BUFFER_FREE_LIMIT - len(live)))]
    todo = [p for p in queue if p["id"] not in state]
    print(f"{len(queue)} Pins in queue, {len(todo)} left, {len(live)} scheduled in Buffer, {len(slots)} free slots now")

    def save():
        if not DRY:
            json.dump(state, open(path, "w", encoding="utf-8"), indent=1)

    failed = False
    for p in todo:
        if not slots:
            break
        if status(p["image"]) != 200:
            print(f"::warning::{p['id']} skipped, image not reachable: {p['image']}"); continue
        if status(p["link"]) in (404, 410):
            print(f"::warning::{p['id']} skipped, page is offline: {p['link']}"); continue
        due = slots.pop(0)
        if DRY:
            print(f"DRY RUN {iso(due)}  {p['board']}  |  {p['title']}"); continue
        res = gql("""mutation($i: CreatePostInput!) { createPost(input: $i) { __typename
            ... on PostActionSuccess { post { id dueAt } } ... on MutationError { message } } }""",
                  {"i": {"channelId": chan, "text": p["description"], "schedulingType": "automatic", "mode": "customScheduled", "dueAt": iso(due),
                         "assets": [{"image": {"url": p["image"], "metadata": {"altText": p["alt"]}}}],
                         "metadata": {"pinterest": {"boardServiceId": boards[p["board"]], "title": p["title"], "url": p["link"]}}}})["createPost"]
        if not res.get("post"):
            print(f"::error::{p['id']} refused by Buffer: {res.get('message')}"); failed = True; break
        state[p["id"]] = {"post": res["post"]["id"], "due": iso(due)}
        save()
        print(f"OK {iso(due)}  {p['board']}  |  {p['title']}")
        time.sleep(float(os.environ.get("PAUSE", 2)))
    save()
    left = sum(p["id"] not in state for p in queue)
    if left < 18:
        print(f"::warning::Only {left} Pins left in queue.json. Add new images.")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
