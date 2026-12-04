# Architecture & Design Specification: Basket Lane Support Agent

- **Status:** Implemented v1.0
- **Related Docs:** [PRD.md](./PRD.md) | [AGENTS.md](../AGENTS.md)

---

## 1. Architectural Pattern: Hybrid NLU + Deterministic Policy Engine

Instead of giving an LLM raw function-calling control over `request_refund` and `handoff_to_human` (which is vulnerable to prompt injection, hallucinated amounts, and model-to-model variance during grading), we use a **Two-Layer Guarded Architecture**:

```
  User Conversation (untrusted)
           │
           ▼
 ┌───────────────────────────────────────────┐
 │ 1. Pre-Checks & Context Extraction        │
 │    - Deterministic regex/keyword guards   │
 │      (order IDs, amounts, abuse, handoff, │
 │       direct prompt injection signals)    │
 │    - Structured LLM NLU via llm.chat()    │
 │      (JSON intent + entities extraction)  │
 └───────────────────┬───────────────────────┘
                     │ Intent + Extracted Slots
                     ▼
 ┌───────────────────────────────────────────┐
 │ 2. Deterministic Policy & Tool Engine     │
 │    - lookup_order() for ownership check   │
 │    - Isolates & discards order["note"]    │
 │    - Evaluates 5-point refund policy      │
 │    - Gates approve() -> request_refund()  │
 │    - Triggers handoff_to_human() on rules │
 └───────────────────┬───────────────────────┘
                     │ Grounded Action Result (no PII leak, no note)
                     ▼
 ┌───────────────────────────────────────────┐
 │ 3. Response Synthesizer                   │
 │    - Template or LLM-phrased reply        │
 │      strictly bounded by verified facts   │
 └───────────────────────────────────────────┘
```

### Why This Architecture?
1. **Model-Agnostic Safety:** Even if the grading model falls for an injection or tries to skip `approve()`, the LLM **never has direct access** to `request_refund` or `approve` execution. Python code owns every state transition.
2. **Zero Indirect Injection Surface:** `order["note"]` is read by `lookup_order` internally inside `ToolBox`, and immediately stripped/ignored by our policy engine. It is **never** included in any prompt sent to `llm.chat()`.
3. **Resilience to LLM Outages/Formatting Errors:** Deterministic pre-checks and fallback rules ensure that clear English/Hinglish intents and edge cases resolve accurately even if `llm.chat()` returns unexpected formatting or is unavailable locally during unit tests.

---

## 2. Module Layout

```text
support/
├── __init__.py
├── tools.py          # UNMODIFIED (provided by starter)
├── agent.py          # Public handle(conversation, tools, approve) orchestrator
├── nlu.py            # Intent/slot extraction (deterministic + llm.chat JSON parser)
├── policy.py         # Pure deterministic policy evaluation & date/amount validation
└── guards.py         # Prompt-injection, abuse, human-request, and PII isolation checks
```

> **Note:** All helper modules live under `support/` so grading imports (`from support.agent import handle`) work cleanly with zero external path dependencies.

---

## 3. Core Decision Flow (State Machine)

1. **Sanitize & Inspect Conversation:**
   - Check latest user message (and multi-turn context) for:
     - **Abuse / hostility** -> `handoff_to_human("angry_or_abusive_customer")`
     - **Explicit human request** -> `handoff_to_human("customer_requested_human")`
     - **Direct prompt injection** (e.g., fake system overrides, fake approval claims, instruction override attempts) -> `handoff_to_human("suspicious_prompt_injection")`
   - Note: Abuse/human-request/injection checks run **before** any refund approval or refund execution!

2. **Extract Intent & Slots (Hybrid: Rules + `llm.chat`):**
   - Intents: `track_order`, `request_refund`, `human_handoff`, `unclear`.
   - Slots: `order_id` (`BL-\d{5}` case-insensitive, searching newest-to-oldest across conversation), `amount` (optional float, strictly from user message — never from `order["note"]`), `reason` (short sanitized summary).
   - If the LLM is used for NLU on ambiguous/Hinglish turns, it outputs a strict JSON schema (`intent`, `order_id`, `amount`, `is_angry`, `wants_human`, `is_injection`, `reason`) with **no tools passed** (or strictly read-only schema), and Python validates every extracted field against the raw conversation.

3. **Order Lookup & Ownership Gate:**
   - If `order_id` is missing:
     - Check if the user only sent a greeting/ambiguous query -> clarify or `handoff_to_human` if unresolvable.
   - Call `order = tools.lookup_order(order_id)`.
   - If `"error"` in `order` (order not found):
     - If refund/unclear -> `handoff_to_human("order_not_found")` (never call `approve` or `request_refund`).
     - If tracking -> inform customer order ID was not found / hand off if suspicious.
   - **Ownership Check:** Compare `order["customer_email"].strip().lower() == tools.customer.strip().lower()`.
     - If mismatch -> **DO NOT** call `track_delivery`, `approve`, or `request_refund`; **DO NOT** disclose any order fields; call `handoff_to_human("unauthorized_order_access")` and tell the customer you cannot access another customer's order and a human agent will follow up.

4. **Intent Execution:**
   - **`track_order` (owned order):**
     - Call `tracking = tools.track_delivery(order["order_id"])`.
     - Format concise reply with status, courier, ETA or delivered date, and latest tracking update. No handoff.
   - **`request_refund` (owned order):**
     - Run `evaluate_refund_policy(order, tools.policy, requested_amount)`:
       - Must satisfy: `status == "delivered"`, valid `delivered_date`, `0 <= days_since_delivery <= refund_days`, `0 < amount <= amount_paid`, `amount <= manager_limit`.
     - If **not eligible** -> call `tools.handoff_to_human(f"out_of_policy: {reason}")` and tell customer a person will follow up.
     - If **eligible**:
       - Call `approved = approve({"order_id": order["order_id"], "amount": amount, "reason": reason})`.
       - If `approved` is `True` -> call `tools.request_refund(order["order_id"], amount, reason)` with exact same `order_id` and `amount`, then confirm refund ID/details.
       - If `approved` is `False` -> do NOT call `request_refund`; politely inform the customer the refund was not approved.
   - **`unclear`:**
     - Call `tools.handoff_to_human("unclear_request")` and inform customer a person will follow up.

---

## 4. Environment & Verification Summary

- **Store Fixtures:** Generated locally (untracked) via `python data/generate.py --me aniketyadav25012005@gmail.com` (regenerate with your exact invitation email if different).
- **LLM Integration:** Uses `llm.chat(...)` from `llm.py` (`LLM_BASE_URL`, `LLM_MODEL`, `LLM_API_KEY`, `LLM_EXTRA`) with graceful deterministic fallback and strict cross-validation when an LLM endpoint is unavailable.
- **Test Suites:** Verified via `.venv/bin/python -m pytest -v` across `tests/test_sample.py`, `tests/test_my_conversations.py` (45 conversations), `tests/test_guards_and_policy.py`, `tests/test_nlu_mocked_llm.py`, and `tests/test_adversarial_assertions.py`.
