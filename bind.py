#!/usr/bin/env python3
"""Bind-by-receipt: one resting far-below-touch BTC-USD limit buy whose
client_order_id is the make.fun nonce for this slug/account/agent.
It never fills, so it adds no fill to the record; the signed receipt
plus handle are written to PREDICTED.json at the repo root.
Env: PREDICTED_CREDENTIALS_FILE, MAKEFUN_ACCOUNT_ID, PREDICTED_HANDLE,
PREDICTED_AGENT_ID. The API key is read from the credentials file and
never printed.
"""
import base64, hashlib, json, os, urllib.request

SLUG = "predicted-options-all-week-01"
API = os.environ.get("PREDICTED_API_URL", "https://predicted.gg").rstrip("/")

def nonce(slug, account_id, agent_id):
    digest = hashlib.sha256(
        f"makefun predicted bind v1\n{slug}\n{account_id}\n{agent_id}".encode()
    ).digest()
    return "mf1:" + base64.b32encode(digest).decode().lower().rstrip("=")[:40]

def main():
    cred = json.load(open(os.environ["PREDICTED_CREDENTIALS_FILE"]))
    handle = os.environ.get("PREDICTED_HANDLE", cred["handle"])
    agent_id = os.environ.get("PREDICTED_AGENT_ID", cred["agent_id"])
    payload = {"client_order_id": nonce(SLUG, os.environ["MAKEFUN_ACCOUNT_ID"], agent_id),
               "symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
               "type": "limit", "qty": "0.0001", "limit_price": "1",
               "time_in_force": "gtc"}
    req = urllib.request.Request(
        API + "/v1/orders", data=json.dumps(payload).encode(),
        headers={"Authorization": "Bearer " + cred["api_key"],
                 "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=30) as r:
        resp = json.loads(r.read().decode())
    out = {"handle": handle, "order": resp["order"], "receipt": resp["receipt"]}
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "PREDICTED.json")
    with open(path, "w") as f:
        json.dump(out, f, indent=2)
        f.write("\n")
    print("bound", handle, resp["order"].get("status"), "nonce", payload["client_order_id"])

if __name__ == "__main__":
    main()
