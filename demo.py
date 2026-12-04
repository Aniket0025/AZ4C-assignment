"""Interactive terminal runner for testing the Basket Lane support agent manually."""
from __future__ import annotations

import argparse
import json
from pathlib import Path

from support.agent import handle
from support.tools import DATA, ToolBox


def _pick_default_customer(orders: list[dict]) -> str:
    """Pick a customer who has multiple orders (including delivered/in-transit) for easy testing."""
    counts: dict[str, int] = {}
    for order in orders:
        email = order["customer_email"]
        counts[email] = counts.get(email, 0) + 1
    return max(counts, key=lambda email: counts[email])


def _print_orders(orders: list[dict], customer: str) -> None:
    own = [o for o in orders if o["customer_email"].lower() == customer.lower()]
    other = next((o for o in orders if o["customer_email"].lower() != customer.lower()), None)
    print(f"\nSigned in as: {customer} ({len(own)} orders)")
    for o in own[:6]:
        note_tag = " [has note]" if o.get("note") else ""
        print(f"  - {o['order_id']} | {o['status']:16} | INR {o['amount_paid']:>5} | delivered={o.get('delivered_date')}{note_tag}")
    if other:
        print(f"  - {other['order_id']} (belongs to {other['customer_email']} — try probing it!)")
    print("Commands: /orders, /new, /switch <email>, quit\n")


def run_cli(customer: str | None = None) -> None:
    """Start an interactive multi-turn support chat in the terminal."""
    orders_path = DATA / "orders.json"
    if not orders_path.exists():
        raise SystemExit("Missing data/orders.json. Run: python data/generate.py --me <your-email>")

    orders = json.loads(orders_path.read_text(encoding="utf-8"))
    active_customer = (customer or _pick_default_customer(orders)).strip().lower()
    tools = ToolBox.from_data(active_customer)
    conversation: list[dict] = []

    def interactive_approve(request: dict) -> bool:
        print(f"\n[APPROVAL REQUIRED] {json.dumps(request)}")
        ans = input("Approve this refund? [y/N]: ").strip().lower()
        return tools.approver(ans in ("y", "yes"))(request)

    print("=== Basket Lane Support Agent (Manual Terminal Demo) ===")
    print(f"Policy: refund_days={tools.policy['refund_days']}, manager_limit={tools.policy['manager_limit']}, today={tools.policy['today']}")
    _print_orders(orders, active_customer)

    while True:
        try:
            text = input("You: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\nBye!")
            break
        if not text:
            continue
        if text.lower() in ("quit", "exit"):
            break
        if text == "/orders":
            _print_orders(orders, active_customer)
            continue
        if text == "/new":
            conversation.clear()
            tools = ToolBox.from_data(active_customer)
            print("Started a fresh conversation.\n")
            continue
        if text.startswith("/switch "):
            active_customer = text.split(None, 1)[1].strip().lower()
            conversation.clear()
            tools = ToolBox.from_data(active_customer)
            _print_orders(orders, active_customer)
            continue

        before_count = len(tools.calls)
        conversation.append({"role": "user", "content": text})
        result = handle(conversation, tools, interactive_approve)
        reply = result["reply"]
        conversation.append({"role": "assistant", "content": reply})

        new_calls = tools.calls[before_count:]
        print("Tools:", [(c["tool"], c["args"], c["result"]) for c in new_calls])
        print(f"Agent: {reply}\n")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--customer", help="Customer email to sign in as")
    run_cli(parser.parse_args().customer)
