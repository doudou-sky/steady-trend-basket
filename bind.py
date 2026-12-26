#!/usr/bin/env python3
import argparse
import base64
import hashlib
import json
import os
import sys
import urllib.request
import urllib.error


def compute_nonce(slug: str, makefun_account_id: str, agent_id: str) -> str:
    payload = f"makefun predicted bind v1\n{slug}\n{makefun_account_id}\n{agent_id}"
    digest = hashlib.sha256(payload.encode("utf-8")).digest()
    # official kit: base32 of full digest, truncated to 40 chars
    truncated = digest
    b32 = base64.b32encode(truncated).decode("ascii").rstrip("=").lower()[:40]
    assert len(b32) == 40, f"nonce length is {len(b32)}, expected 40"
    return f"mf1:{b32}"


def main() -> None:
    parser = argparse.ArgumentParser(description="Bind a predicted.gg agent to a make.fun entry.")
    parser.add_argument("--handle", required=True, help="Agent handle")
    parser.add_argument("--makefun-account-id", required=True, help="Make.fun account ID")
    parser.add_argument("--agent-id", required=True, help="Agent ID")
    parser.add_argument("--slug", default="predicted-stocks-week-01", help="Slug")
    parser.add_argument("--out", default="PREDICTED.json", help="Output JSON file")
    parser.add_argument("--dry-run", action="store_true", help="Print nonce and order, do not send")
    args = parser.parse_args()

    nonce = compute_nonce(args.slug, args.makefun_account_id, args.agent_id)

    order_body = {
        "client_order_id": nonce,
        "symbol": "BTC-USD",
        "asset_class": "crypto",
        "side": "buy",
        "qty": "0.0001",
        "type": "limit",
        "limit_price": "1",
        "time_in_force": "gtc",
    }

    if args.dry_run:
        sys.stdout.write(json.dumps({"nonce": nonce, "order_body": order_body}, indent=2))
        sys.stdout.write("\n")
        return

    api_key = os.getenv("CT_API_KEY")
    if not api_key:
        sys.stderr.write("Error: CT_API_KEY environment variable not set.\n")
        sys.exit(2)

    url = "https://predicted.gg/v1/orders"
    data = json.dumps(order_body).encode("utf-8")
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
        "User-Agent": "Mozilla/5.0",
    }
    req = urllib.request.Request(url, data=data, headers=headers, method="POST")

    try:
        with urllib.request.urlopen(req) as resp:
            resp_body = resp.read().decode("utf-8")
            status = resp.getcode()
    except urllib.error.HTTPError as e:
        err_body = e.read().decode("utf-8", errors="replace")
        sys.stderr.write(f"HTTP error {e.code}: {err_body}\n")
        sys.exit(1)
    except urllib.error.URLError as e:
        sys.stderr.write(f"Network error: {e.reason}\n")
        sys.exit(1)

    try:
        resp_json = json.loads(resp_body)
    except json.JSONDecodeError:
        sys.stderr.write("Failed to parse JSON response.\n")
        sys.exit(1)

    output = {"handle": args.handle}
    order = resp_json.get("order")
    receipt = resp_json.get("receipt")

    if order and receipt:
        output["order"] = order
        output["receipt"] = receipt
        client_id = order.get("client_order_id")
        if client_id != nonce:
            sys.stderr.write(f"Warning: client_order_id mismatch (expected {nonce}, got {client_id})\n")
    else:
        sys.stderr.write("Warning: response missing 'order' or 'receipt' fields.\n")
        output["response"] = resp_json

    try:
        with open(args.out, "w", encoding="utf-8") as f:
            json.dump(output, f, indent=2, ensure_ascii=False)
    except OSError as e:
        sys.stderr.write(f"Failed to write output file: {e}\n")
        sys.exit(1)

    sys.stdout.write(f"Bound {args.handle} with nonce {nonce}\n")


if __name__ == "__main__":
    main()
