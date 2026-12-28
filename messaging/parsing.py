"""
OTP + link extraction.

Given an SMS body and the owner's SenderRules, decide whether to keep the
message and pull out (a) the verification code and (b) any URLs.
"""
import re

# A URL anywhere in the text.
URL_RE = re.compile(r"\bhttps?://[^\s<>\"')]+", re.IGNORECASE)

# Default OTP detector: a standalone 4-8 digit run, preferring ones that sit
# near a keyword like "code", "otp", "verification", "pin".
_OTP_NEAR_KEYWORD = re.compile(
    r"(?:code|otp|pin|verification|verify|password|token|kode|कोड)[^\d]{0,20}(\d{4,8})",
    re.IGNORECASE,
)
_OTP_BARE = re.compile(r"(?<!\d)(\d{4,8})(?!\d)")


def extract_links(body: str):
    seen, out = set(), []
    for m in URL_RE.finditer(body or ""):
        url = m.group(0).rstrip(".,);:]")
        if url not in seen:
            seen.add(url)
            out.append(url)
    return out


def extract_otp(body: str, otp_regex: str = ""):
    body = body or ""
    if otp_regex:
        try:
            m = re.search(otp_regex, body)
            if m:
                return (m.group(1) if m.groups() else m.group(0)).strip()
        except re.error:
            pass  # bad custom regex -> fall through to defaults
    m = _OTP_NEAR_KEYWORD.search(body)
    if m:
        return m.group(1)
    m = _OTP_BARE.search(body)
    if m:
        return m.group(1)
    return ""


def _matches(rule, sender: str, body: str) -> bool:
    sender = (sender or "").lower()
    body_l = (body or "").lower()
    if rule.sender_contains and rule.sender_contains.lower() not in sender:
        return False
    if rule.body_contains and rule.body_contains.lower() not in body_l:
        return False
    return True


def parse_message(sender: str, body: str, rules):
    """
    rules: ordered iterable of active SenderRule (lowest priority first).
    Returns dict: {matched_rule, otp, links, category, keep}.

    If there are rules and none match, keep=False (the SMS is ignored).
    If there are no rules at all, everything is kept (open mode) and parsed
    with the default detectors.
    """
    rules = list(rules)
    matched = None
    for rule in rules:
        if _matches(rule, sender, body):
            matched = rule
            break

    if rules and matched is None:
        return {"matched_rule": None, "otp": "", "links": [], "category": "other", "keep": False}

    otp_regex = matched.otp_regex if matched else ""
    want_links = matched.extract_links if matched else True

    otp = extract_otp(body, otp_regex)
    links = extract_links(body) if want_links else []

    if otp and links:
        category = "both"
    elif otp:
        category = "otp"
    elif links:
        category = "link"
    else:
        category = "other"

    return {"matched_rule": matched, "otp": otp, "links": links, "category": category, "keep": True}
