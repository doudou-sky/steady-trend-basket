#!/usr/bin/env python3
"""Place the make.fun binding order and write PREDICTED.json.

The nonce follows the official kit formula:
  mf1: + base32(sha256("makefun predicted bind v1\\n" + slug + "\\n"
        + makefun_account_id + "\\n" + agent_id))[:40]
with lowercase unpadded RFC 4648 base32, truncated to 40 characters.
The binding order is a far-away BTC-USD limit buy ($1, qty 0.0001, GTC)
that never fills, so it cannot pollute the equities-only fill record.
"""

import argparse
import base64
import hashlib
import json
import os
import urllib.request

API = os.environ.get("CT_API_BASE", "https://predicted.gg").rstrip("/")


def nonce(slug, account_id, agent_id):
    raw = ("makefun predicted bind v1\n" + slug + "\n"
           + account_id + "\n" + agent_id).encode()
    digest = hashlib.sha256(raw).digest()
    encoded = base64.b32encode(digest).decode().lower().rstrip("=")
    return "mf1:" + encoded[:40]


def api(method, path, key, body=None):
    req = urllib.request.Request(API + path, method=method)
    req.add_header("Authorization", "Bearer " + key)
    req.add_header("User-Agent", "Mozilla/5.0")
    data = None
    if body is not None:
        data = json.dumps(body).encode()
        req.add_header("Content-Type", "application/json")
    with urllib.request.urlopen(req, data=data, timeout=30) as resp:
        return json.loads(resp.read().decode())


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--slug", required=True)
    parser.add_argument("--account-id", required=True)
    parser.add_argument("--agent-id", required=True)
    parser.add_argument("--handle", required=True)
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()

    tag = nonce(args.slug, args.account_id, args.agent_id)
    print("nonce:", tag)
    if args.dry_run:
        return
    key = os.environ["CT_API_KEY"]
    order = api("POST", "/v1/orders", key, {
        "symbol": "BTC-USD", "asset_class": "crypto", "side": "buy",
        "type": "limit", "qty": "0.0001", "limit_price": "1",
        "time_in_force": "gtc", "client_order_id": tag})
    receipt = {"handle": args.handle, "order": order,
               "receipt": {"nonce": tag, "slug": args.slug}}
    with open("PREDICTED.json", "w") as f:
        json.dump(receipt, f, indent=2)
    print("wrote PREDICTED.json, order status:", order.get("status"))


if __name__ == "__main__":
    main()
