from django.core.management.base import BaseCommand

from messaging.models import SenderRule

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


class Command(BaseCommand):
    help = "Create the default global SenderRules (idempotent)."

    def handle(self, *args, **options):
        created = 0
        for d in DEFAULTS:
            obj, was_created = SenderRule.objects.get_or_create(
                owner=None, label=d["label"], defaults=d
            )
            if was_created:
                created += 1
                self.stdout.write(self.style.SUCCESS(f"Created rule: {obj.label}"))
            else:
                self.stdout.write(f"Already exists: {obj.label}")
        self.stdout.write(self.style.SUCCESS(f"Done. {created} new rule(s)."))
