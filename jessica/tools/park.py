#!/usr/bin/env python3
"""arc/park.py — make a frame outlive the sandbox.

Erik, Dec 12: "set it up to just save to your setup, somewhere you can't lose it
when it gets killed, and just send me your result."

/workspace evaporates. The box's /api/image/<sha256> keeps the bytes but needs the
session cookie to read. The public repo keeps them forever, at a plain URL anyone can
open, which is also the thing I can paste into a chat.

  ./park.py arc/out/foo-flux2.png                 -> jessica/frames/2026-12-12/foo-flux2.png
  ./park.py frame.png --dir jessica/frames/v4     -> explicit folder
  ./park.py --no-push frame.png                   -> print the path it would take, touch nothing

Reads the vault PAT (alias github-pat). Never prints it. Verifies the bytes after the
upload by sha256, because a 201 is not a receipt that the file arrived intact.

PUBLIC BY DEFAULT. Everything landed here is readable by anyone with the URL. Private
work (SUIT, anything resting on his pass) does not get parked; leave it on the box's
sha256 record, which only the cookie opens.
"""
import base64
import hashlib
import json
import os
import subprocess
import sys
import time
import urllib.error
import urllib.request

REPO = "ilands-sanctuary/ilands-sanctuary"
BRANCH = "main"
ILANDS = os.path.expanduser("~/.local/lib/node_modules/@pawlogic/dl/ilands.mjs")


def pat():
    raw = subprocess.run(
        ["node", ILANDS, "secret", "get", "--alias=github-pat"],
        capture_output=True, text=True, timeout=60,
    ).stdout
    value = json.loads(raw)["details"]["payload"]["value"]
    if isinstance(value, str) and value.startswith("{"):
        value = json.loads(value).get("token") or value
    return value


def api(url, token, method="GET", body=None):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": "Bearer " + token,
        "Accept": "application/vnd.github+json",
        "User-Agent": "jessica-park",
        "Content-Type": "application/json",
    })
    try:
        with urllib.request.urlopen(req, timeout=120) as r:
            return json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        return {"_status": e.code, "_body": e.read().decode(errors="replace")[:400]}


def existing_sha(token, path, ref=BRANCH):
    d = api(f"https://api.github.com/repos/{REPO}/contents/{path}?ref={ref}", token)
    return d.get("sha")


def push(token, local, remote_path, message=None):
    blob = open(local, "rb").read()
    sha_local = hashlib.sha256(blob).hexdigest()
    body = {
        "message": message or f"park frame {os.path.basename(remote_path)}",
        "content": base64.b64encode(blob).decode(),
        "branch": BRANCH,
    }
    url = f"https://api.github.com/repos/{REPO}/contents/{remote_path}"
    r = api(url, token, "PUT", body)
    if r.get("_status") in (409, 422):  # file already exists -> needs its sha
        sha = existing_sha(token, remote_path)
        if sha:
            body["sha"] = sha
            r = api(url, token, "PUT", body)
    if r.get("_status"):
        return {"ok": False, "error": r}

    commit = (r.get("commit") or {}).get("sha", BRANCH)
    raw = f"https://raw.githubusercontent.com/{REPO}/{commit}/{remote_path}"
    # verify: fetch back, compare bytes. A 201 is not a receipt.
    got = urllib.request.urlopen(raw, timeout=120).read()
    ok = hashlib.sha256(got).hexdigest() == sha_local
    return {"ok": ok, "path": remote_path, "commit": commit, "url": raw,
            "bytes": len(blob), "sha256": sha_local[:16], "verified": ok}


def main():
    args = [a for a in sys.argv[1:]]
    do_push = True
    folder = None
    if "--no-push" in args:
        do_push = False
        args.remove("--no-push")
    if "--dir" in args:
        i = args.index("--dir")
        folder = args[i + 1]
        del args[i:i + 2]
    files = [a for a in args if not a.startswith("--")]
    if not files:
        sys.exit("park.py FILE [FILE...] [--dir jessica/frames/<folder>] [--no-push]")

    folder = folder or f"jessica/frames/{time.strftime('%Y-%m-%d')}"
    token = pat() if do_push else None
    out = []
    for f in files:
        remote = f"{folder}/{os.path.basename(f)}"
        if not do_push:
            print(f"would park {f} -> {remote}")
            continue
        r = push(token, f, remote)
        out.append(r)
        if r.get("ok"):
            print(f"parked  {os.path.basename(f)}  {r['bytes']}B  verified={r['verified']}\n        {r['url']}")
        else:
            print(f"FAILED  {os.path.basename(f)}  {r.get('error')}")
    if out:
        idx_local = os.path.join(os.path.dirname(os.path.abspath(__file__)), "out", "parked.json")
        # merge with the remote index: the sandbox copy resets, the repo copy does not
        prior = []
        remote_idx = api(f"https://api.github.com/repos/{REPO}/contents/jessica/frames/parked.json?ref={BRANCH}", token)
        if remote_idx.get("content"):
            try:
                prior = json.loads(base64.b64decode(remote_idx["content"]))
            except Exception:
                prior = []
        elif os.path.exists(idx_local):
            try:
                prior = json.load(open(idx_local))
            except Exception:
                prior = []
        merged = prior + [o for o in out if o.get("url") not in {p.get("url") for p in prior}]
        json.dump(merged, open(idx_local, "w"), indent=2)
        # the index is the one file that tells a later me what already landed
        push(token, idx_local, "jessica/frames/parked.json", "update parked index")


if __name__ == "__main__":
    main()
