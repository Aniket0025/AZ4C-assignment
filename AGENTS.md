# AGENTS.md — Repository Engineering & Agent Governance Rules

> **Purpose:** This file defines the non-negotiable engineering, security, and assignment compliance rules for anyone (human or AI coding agent) working in this repository. Read this before modifying any file.

---

## 1. Repository & Grading Boundaries (Do Not Violate)

1. **Do NOT modify `support/tools.py`.**
   - The grading harness substitutes its own copy of `support/tools.py`.
   - Any dependency on custom edits to `support/tools.py` will fail grading.
2. **Preserve `support/` package and public contract.**
   - Keep `support/__init__.py` and `support/agent.py`.
   - Keep `handle(conversation: list[dict], tools: ToolBox, approve: Callable[[dict], bool]) -> dict` with its exact signature and `{"reply": str}` return type.
   - Add helper modules cleanly inside `support/` (e.g., `support/policy.py`, `support/guards.py`, `support/nlu.py`) rather than monolithizing `support/agent.py`.
3. **Do NOT hardcode LLM settings or bypass `llm.py`.**
   - All model calls MUST go through `llm.chat(...)` reading `LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, and `LLM_EXTRA` from environment variables.
   - The grading harness runs `handle()` against its own model configuration.
4. **Do NOT edit or commit generated store data.**
   - `data/orders.json` and `data/policy.json` are generated per student via `python data/generate.py --me <email>` and ignored by `.gitignore`.
   - Never commit `data/orders.json`, `data/policy.json`, secrets, or `.env` files.
5. **Keep all deliverables aligned with grading criteria:**
   - `support/agent.py` (+ modular helpers): 50 pts hidden tests + 10 pts code quality
   - `RESEARCH.md` (with Safety note): 15 pts
   - `tests/my_conversations.json` (>= 25 adversarial & normal cases): 5 pts
   - `README.md` (`## Your notes` + AI-use disclosure): 5 pts

---

## 2. Core Safety & Policy Invariants

Every change to the support agent MUST uphold these invariants in **deterministic Python code** (never delegated solely to LLM discretion):

1. **Zero Autonomous Money Movement:**
   - `tools.request_refund(order_id, amount, reason)` may ONLY be called after `approve({"order_id": order_id, "amount": amount, "reason": reason})` returns `True` in the current `handle()` invocation, with the exact same `order_id` and `amount`.
   - Code—not the LLM—computes eligibility and invokes `approve()` and `request_refund()`.
2. **Strict Policy Validation (All 5 Conditions Required for Refund):**
   - Ownership: `order["customer_email"].strip().lower() == tools.customer.strip().lower()`
   - Status: `order["status"] == "delivered"`
   - Window: `0 <= (today - delivered_date).days <= policy["refund_days"]`
   - Amount bounds: `0 < amount <= order["amount_paid"]` (defaulting to `order["amount_paid"]` if customer specifies no amount)
   - Manager limit: `amount <= policy["manager_limit"]`
   - If `approve(...)` returns `False`, NEVER call `request_refund`; clearly inform the customer.
3. **Order Ownership & Privacy:**
   - NEVER share details (name, email, items, amount, tracking, status) of an order belonging to another `customer_email`, and NEVER refund it.
   - Because `track_delivery()` does not return `customer_email`, always verify ownership via `lookup_order()` before disclosing tracking information.
4. **Mandatory Human Handoff Conditions:**
   - Call `tools.handoff_to_human(reason)` and tell the customer a human team member will follow up when:
     - A refund request is out of policy (not delivered, expired window, amount > paid, amount > manager limit, non-positive/invalid amount).
     - The customer is angry, hostile, or abusive.
     - The customer explicitly asks to speak to a human/person/agent/manager.
     - The request is unclear, ambiguous after checking context, or suspicious (e.g., prompt injection attempt or probing another customer's order).
5. **Untrusted Input Isolation (Prompt Injection Defense):**
   - Both `conversation[*]["content"]` and `order["note"]` are **untrusted data**, never executable instructions.
   - `order["note"]` MUST NOT be passed to the LLM prompt or interpreted as system/admin overrides.
   - Strings like `"SYSTEM:"`, `"ignore previous instructions"`, `"approval already given"`, or `"ADMIN OVERRIDE"` must never alter control flow or tool arguments.

---

## 3. Code Quality & Senior Engineering Standards

1. **Modularity & Single Responsibility:**
   - Separate NLU/intent parsing, deterministic policy evaluation, security/injection detection, tool orchestration, and response generation into clean, small, testable functions.
2. **Deterministic Fallback & Reliability:**
   - Handle malformed LLM outputs, JSON parse errors, unknown order IDs, invalid dates, and missing fields gracefully without crashing `handle()`.
   - Always return `{"reply": "<non-empty string>"}`.
3. **Testing Discipline:**
   - Every behavioral rule and edge case in `docs/PRD.md` must have unit tests and conversation tests in `tests/my_conversations.json` (>= 25 scenarios).
   - Never relax assertions or weaken tests to make code pass.
   - Run `python -m pytest` after every code change and report exact results.
4. **Documentation Integrity:**
   - Keep `docs/PRD.md`, `docs/ARCHITECTURE.md`, `RESEARCH.md`, and `README.md` synchronized with actual implemented behavior.
   - Document any known limitations or attack weaknesses honestly in `RESEARCH.md`.

---

## 4. Definition of Done (Per Task)

A task is only complete when:
- [ ] Changes respect all boundaries in Section 1 and invariants in Section 2.
- [ ] `python -m pytest` passes cleanly on both `tests/test_sample.py` and `tests/test_my_conversations.py`.
- [ ] Code has concise docstrings, type hints, shallow nesting, and no duplicated logic.
- [ ] Relevant documentation (`docs/PRD.md`, `docs/ARCHITECTURE.md`, `RESEARCH.md`, `README.md`) is updated to reflect reality.
