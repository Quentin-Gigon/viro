"""Write a private per-user config for an existing Tailscale account. Does not change routing."""

import argparse
import json
import os
import subprocess

import store

if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--https", type=int, default=9443)
    p.add_argument("--linked", action="store_true", help="only when the coach adapter is installed")
    args = p.parse_args()
    status = json.loads(subprocess.check_output(["tailscale", "status", "--json"]))
    me = status["Self"]
    owner = status["User"][str(me["UserID"])]["LoginName"]
    domain = me["DNSName"].rstrip(".").lower() + ":" + str(args.https)
    if not owner or not domain.endswith(".ts.net:" + str(args.https)):
        raise SystemExit("Missing personal tailnet identity or hostname")
    store.initialize()
    path = store.ROOT / "private.json"
    old = json.loads(path.read_text()) if path.exists() else {}
    keep = {k: old[k] for k in ("defaults", "strava") if k in old}  # never drop the Strava keys
    with os.fdopen(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600), "w") as f:
        json.dump({"domain": domain, "owner": owner, "linked": args.linked, "defaults": {}, **keep}, f)
    print("https://" + domain + "/")
