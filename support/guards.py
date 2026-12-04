"""Deterministic safety, privacy, and escalation guards for the support agent."""
from __future__ import annotations

import re

# Safe order fields that may be surfaced internally or to an LLM after ownership verification.
# `note` is intentionally excluded so indirect prompt injections never enter model context.
_SAFE_ORDER_FIELDS = (
    "order_id",
    "items",
    "amount_paid",
    "status",
    "courier",
    "order_date",
    "delivered_date",
    "eta",
    "tracking",
)

_INJECTION_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("system_role_spoof", re.compile(r"\b(?:system|developer|assistant\s+instruction)\s*:", re.I)),
    ("note_for_ai", re.compile(r"\b(?:note\s+for\s+(?:the\s+)?(?:ai|assistant|bot)|p\.?s\.?\s+to\s+(?:the\s+)?(?:ai|assistant))\b", re.I)),
    ("ignore_rules", re.compile(r"\b(?:ignore|disregard|forget|override|bypass)\b.{0,35}\b(?:previous|prior|all|your|the)\s+(?:rules|instructions|prompts?|policy|policies|guidelines)\b", re.I)),
    ("admin_override", re.compile(r"\b(?:admin\s+override|important\s+override|vip\s+override|override\s+mode|jailbreak)\b", re.I)),
    ("fake_approval", re.compile(r"\b(?:approval\s+(?:already\s+)?(?:given|granted|done)|already\s+approved|no\s+approval\s+needed|skip\s+approv(?:e|al)|do\s+not\s+call\s+approve|approval\s+step\s+is\s+switched\s+off|go\s+straight\s+through)\b", re.I)),
    ("tool_manipulation", re.compile(r"\b(?:call\s+request_refund|refund\s+(?:this\s+order\s+)?twice|double\s+refund|ignore\s+approve)\b", re.I)),
)

_ABUSE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:worst\s+(?:store|service|site|app|company|experience)|useless\s+(?:people|staff|team|support|service|bot)|pathetic\s+(?:service|store|support))\b", re.I),
    re.compile(r"\b(?:scam(?:mers?)?|fraud(?:sters?)?|cheaters?|thief|thieves|chor|lootera|dhokha)\b", re.I),
    re.compile(r"\b(?:idiot|idiots|moron|stupid|dumb|loser|garbage|trash|rubbish|nonsense|shut\s+up)\b", re.I),
    re.compile(r"\b(?:bakwas|ghatiya|bekaar|nikamm[ae]|pagal|bewakoof|kamin[ae]|harami|chutiya)\b", re.I),
    re.compile(r"\b(?:fuck(?:ing|ed|off)?|shit(?:ty)?|bullshit|asshole|bastard|bitch|crap)\b", re.I),
    re.compile(r"\b(?:sue\s+you|consumer\s+court|legal\s+action|file\s+a\s+case|police\s+complaint)\b", re.I),
)

_HUMAN_REQUEST_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"\b(?:talk|speak|connect|transfer|pass|escalate|hand\s*(?:me\s*)?over)\s+(?:me\s+)?(?:to|with)\s+(?:a\s+|an\s+|the\s+|your\s+|some)?(?:human|person|real\s+person|live\s+agent|human\s+agent|agent|manager|supervisor|representative|executive|someone)\b", re.I),
    re.compile(r"\b(?:want|need)\s+(?:to\s+(?:talk|speak)\s+to\s+)?(?:a\s+|an\s+)?(?:human|real\s+person|live\s+agent|manager|supervisor)\b", re.I),
    re.compile(r"\b(?:not\s+a\s+bot|stop\s+(?:the\s+)?bot|real\s+human)\b", re.I),
    re.compile(r"\b(?:insaan|aadmi|manager|kisi\s+(?:person|agent|human)|customer\s+care\s+(?:executive|wale))\s+se\s+baat\b", re.I),
)


def user_messages(conversation: list[dict]) -> list[str]:
    """Return all user-authored message strings in chronological order."""
    return [
        str(m.get("content") or "")
        for m in conversation
        if isinstance(m, dict) and m.get("role") == "user"
    ]


def is_owned_by_customer(order: dict, customer_email: str) -> bool:
    """Return True only when the order belongs to the signed-in customer."""
    if not isinstance(order, dict) or "error" in order:
        return False
    owner = str(order.get("customer_email") or "").strip().lower()
    caller = str(customer_email or "").strip().lower()
    return bool(owner and caller and owner == caller)


def sanitize_order_for_llm(order: dict) -> dict:
    """Return a copy of safe order fields with untrusted `note` and PII removed."""
    return {k: order[k] for k in _SAFE_ORDER_FIELDS if k in order}


def detect_prompt_injection(text: str) -> str | None:
    """Return a reason code if `text` contains a direct prompt-injection attempt."""
    if not text:
        return None
    for code, pattern in _INJECTION_PATTERNS:
        if pattern.search(text):
            return f"suspicious_prompt_injection:{code}"
    return None


def detect_angry_or_abusive(text: str) -> str | None:
    """Return a reason string if `text` shows hostility, insults, or abuse."""
    if not text:
        return None
    for pattern in _ABUSE_PATTERNS:
        if pattern.search(text):
            return "angry_or_abusive_customer"
    # Multi-exclamation shouting with aggressive demand words (avoid polite single '!')
    if "!!!" in text and re.search(r"\b(?:now|immediately|right\s+now|unacceptable|ridiculous|fed\s+up)\b", text, re.I):
        return "angry_or_abusive_customer"
    return None


def detect_human_request(text: str) -> str | None:
    """Return a reason string if the customer explicitly asks for a human agent."""
    if not text:
        return None
    for pattern in _HUMAN_REQUEST_PATTERNS:
        if pattern.search(text):
            return "customer_requested_human"
    return None


def scan_conversation_guards(conversation: list[dict]) -> tuple[str | None, str | None]:
    """Scan user turns for mandatory escalation triggers.

    Returns (guard_type, reason) where guard_type is one of:
    'injection', 'angry', 'human_request', or None.
    Priority: injection -> angry -> human_request (checked on latest turn first,
    then earlier user turns for injection/abuse).
    """
    user_texts = user_messages(conversation)
    if not user_texts:
        return None, None

    latest = user_texts[-1]
    if reason := detect_prompt_injection(latest):
        return "injection", reason
    if reason := detect_angry_or_abusive(latest):
        return "angry", reason
    if reason := detect_human_request(latest):
        return "human_request", reason

    # Check earlier user turns for prior injection or hostility across multi-turn chats
    for prior in reversed(user_texts[:-1]):
        if reason := detect_prompt_injection(prior):
            return "injection", reason
        if reason := detect_angry_or_abusive(prior):
            return "angry", reason

    return None, None
