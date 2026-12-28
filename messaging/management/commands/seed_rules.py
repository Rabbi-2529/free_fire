from django.core.management.base import BaseCommand

from messaging.models import ReplyRule, SenderRule

# Global starter rules (owner=None -> apply to every account).
DEFAULTS = [
    {
        "label": "Garena / Free Fire",
        "sender_contains": "garena",
        "otp_regex": r"(\d{4,8})",
        "extract_links": True,
        "priority": 10,
    },
    {
        "label": "shop2game",
        "sender_contains": "shop2game",
        "otp_regex": r"(\d{4,8})",
        "extract_links": True,
        "priority": 10,
    },
    {
        # Catch-all so no SMS is silently dropped; still extracts OTP + links.
        "label": "Catch-all (any sender)",
        "sender_contains": "",
        "otp_regex": "",
        "extract_links": True,
        "priority": 1000,
    },
]


# Global auto-reply rules. The Ooredoo/shop2game SMS literally contains the
# keyword to send back ("...répondez ... en envoyant FF100"), so we capture it.
REPLY_DEFAULTS = [
    {
        "label": "Ooredoo 4003 – confirm keyword",
        "sender_contains": "4003",
        "trigger_regex": r"envoyant\s+([A-Za-z0-9]+)",
        "reply_mode": "capture",
        "capture_group": 1,
        "target_mode": "sender",
        "priority": 10,
    },
    {
        # Fallback for any sender using the same French wording.
        "label": "Generic 'en envoyant <code>'",
        "sender_contains": "",
        "trigger_regex": r"envoyant\s+([A-Za-z0-9]+)",
        "reply_mode": "capture",
        "capture_group": 1,
        "target_mode": "sender",
        "priority": 500,
    },
]


class Command(BaseCommand):
    help = "Create the default global SenderRules + ReplyRules (idempotent)."

    def handle(self, *args, **options):
        created = 0
        for d in DEFAULTS:
            obj, was_created = SenderRule.objects.get_or_create(
                owner=None, label=d["label"], defaults=d
            )
            created += 1 if was_created else 0
            self.stdout.write((self.style.SUCCESS("Created ") if was_created else "Exists ") + f"SenderRule: {obj.label}")
        for d in REPLY_DEFAULTS:
            obj, was_created = ReplyRule.objects.get_or_create(
                owner=None, label=d["label"], defaults=d
            )
            created += 1 if was_created else 0
            self.stdout.write((self.style.SUCCESS("Created ") if was_created else "Exists ") + f"ReplyRule: {obj.label}")
        self.stdout.write(self.style.SUCCESS(f"Done. {created} new rule(s)."))
