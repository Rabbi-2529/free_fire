from django.conf import settings
from django.db import models

from devices.models import Device


class SenderRule(models.Model):
    """
    Server-side rule that decides which SMS to keep and how to parse them.
    owner=null means a global default rule.
    """
    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sender_rules",
        null=True,
        blank=True,
    )
    label = models.CharField(max_length=80)
    sender_contains = models.CharField(
        max_length=120, blank=True, help_text="Match if the sender contains this (blank = any sender)"
    )
    body_contains = models.CharField(
        max_length=120, blank=True, help_text="Optional: only match if body contains this"
    )
    otp_regex = models.CharField(
        max_length=200,
        blank=True,
        help_text=r"Regex with one capture group for the code. Blank = use default OTP detector.",
    )
    extract_links = models.BooleanField(default=True)
    priority = models.IntegerField(default=100, help_text="Lower = checked first")
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["priority", "id"]

    def __str__(self):
        return f"{self.label} ({self.sender_contains or 'any'})"


class ReplyRule(models.Model):
    """
    Decides whether (and how) to auto-reply to an incoming SMS.

    For the Ooredoo/shop2game flow the confirmation keyword is inside the
    message itself ("...répondez ... en envoyant FF100"), so the default rule
    captures it with a regex and sends it straight back to the sender.
    """
    REPLY_MODES = [("capture", "Captured from message"), ("fixed", "Fixed text")]
    TARGET_MODES = [("sender", "Reply to sender"), ("number", "Fixed number")]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="reply_rules",
        null=True, blank=True,
    )
    label = models.CharField(max_length=80)
    sender_contains = models.CharField(
        max_length=120, blank=True, help_text="Match the SMS sender, e.g. 4003 (blank = any)"
    )
    trigger_regex = models.CharField(
        max_length=200,
        help_text=r"Body must match this. Capture the keyword, e.g. envoyant\s+([A-Za-z0-9]+)",
    )
    reply_mode = models.CharField(max_length=10, choices=REPLY_MODES, default="capture")
    capture_group = models.IntegerField(default=1, help_text="Which group of trigger_regex is the reply")
    reply_text = models.CharField(max_length=160, blank=True, help_text="Used when reply_mode = fixed")
    target_mode = models.CharField(max_length=10, choices=TARGET_MODES, default="sender")
    target_number = models.CharField(max_length=32, blank=True, help_text="Used when target_mode = number")

    priority = models.IntegerField(default=100)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ["priority", "id"]

    def __str__(self):
        return f"{self.label} ({self.sender_contains or 'any'})"


class RedeemOrder(models.Model):
    """
    A Free Fire / shop2game redeem order, keyed by the player's game ID.

    The operator enters the Player ID + pack here, then does the top-up on
    shop2game; the carrier-billing confirmation SMS is handled automatically
    by the auto-reply rules. This page is the order log / tracker.
    """
    STATUS_CHOICES = [
        ("pending", "Pending"),
        ("confirmed", "Confirmed"),
        ("failed", "Failed"),
        ("cancelled", "Cancelled"),
    ]
    REGION_CHOICES = [
        ("dz", "Algeria"),
        ("sg", "Singapore"),
    ]
    PAYMENT_CHOICES = [
        # Algeria (shop2game) — carrier billing
        ("ooredoo", "Ooredoo"),
        ("djezzy", "Djezzy"),
        ("mobilis", "Mobilis"),
        # Singapore (garena.sg)
        ("shopeepay", "ShopeePay"),
        ("garena_shells", "Garena Shells"),
        ("paypal", "PayPal"),
        ("visa_mc", "Visa / Mastercard"),
        ("razer_gold", "Razer Gold Wallet"),
    ]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="redeem_orders"
    )
    region = models.CharField(max_length=4, choices=REGION_CHOICES, default="dz")
    player_id = models.CharField(max_length=32, db_index=True, help_text="Free Fire player ID")
    player_name = models.CharField(max_length=80, blank=True, help_text="In-game nickname (confirm on shop2game)")
    pack = models.CharField(max_length=60, blank=True, help_text="e.g. Diamond 100")
    amount = models.CharField(max_length=30, blank=True, help_text="Price paid, e.g. US$1")
    payment_method = models.CharField(
        max_length=20, choices=PAYMENT_CHOICES, blank=True, help_text="Carrier billing method"
    )
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending", db_index=True)
    note = models.CharField(max_length=200, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ["-created_at"]

    def __str__(self):
        return f"{self.player_id} – {self.pack or 'redeem'} ({self.status})"


class Purchase(models.Model):
    """
    A real carrier-billing top-up, reconstructed automatically from the SMS flow:

      1. "requested" – carrier asks to confirm ("...l'achat de Free Fire 100
         Diamond ... en envoyant FF100 au 4003")
      2. "replied"   – the app auto-sends the keyword (FF100) back
      3. "success" / "failed" – carrier reports the result

    No Player ID is ever in these SMS, so a Purchase is NOT tied to a
    RedeemOrder; it is the live, real-time record of what the carrier actually
    did. Populated by messaging.purchases from incoming/outgoing messages.
    """
    STATUS_CHOICES = [
        ("requested", "Requested"),
        ("replied", "Keyword sent"),
        ("success", "Success"),
        ("failed", "Failed"),
    ]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="purchases",
        null=True, blank=True,
    )
    device = models.ForeignKey(
        Device, on_delete=models.SET_NULL, null=True, blank=True, related_name="purchases"
    )
    pack = models.CharField(max_length=100, blank=True, help_text="e.g. Free Fire 100 Diamond")
    keyword = models.CharField(max_length=24, blank=True, help_text="Confirmation keyword, e.g. FF100")
    sender = models.CharField(max_length=40, blank=True, help_text="Carrier shortcode, e.g. 4003")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="requested", db_index=True)

    requested_at = models.DateTimeField(null=True, blank=True)
    replied_at = models.DateTimeField(null=True, blank=True)
    completed_at = models.DateTimeField(null=True, blank=True, help_text="When success/failed arrived")
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "-created_at"])]

    def __str__(self):
        return f"{self.pack or self.keyword or 'purchase'} · {self.get_status_display()}"


class Message(models.Model):
    CATEGORY_CHOICES = [
        ("otp", "OTP code"),
        ("link", "Link"),
        ("both", "OTP + link"),
        ("other", "Other"),
    ]
    DIRECTION_CHOICES = [("in", "Received"), ("out", "Sent reply")]

    device = models.ForeignKey(Device, on_delete=models.CASCADE, related_name="messages")
    direction = models.CharField(max_length=3, choices=DIRECTION_CHOICES, default="in", db_index=True)
    client_msg_id = models.CharField(max_length=64, blank=True)
    content_hash = models.CharField(max_length=64, db_index=True)

    sender = models.CharField(max_length=120, db_index=True)
    body = models.TextField()
    sim_slot = models.IntegerField(default=0)

    received_at = models.DateTimeField(help_text="When the phone received the SMS")
    created_at = models.DateTimeField(auto_now_add=True)

    category = models.CharField(max_length=10, choices=CATEGORY_CHOICES, default="other", db_index=True)
    parsed_otp = models.CharField(max_length=32, blank=True)
    parsed_links = models.JSONField(default=list, blank=True)
    matched_rule = models.ForeignKey(
        SenderRule, on_delete=models.SET_NULL, null=True, blank=True, related_name="messages"
    )

    is_read = models.BooleanField(default=False)

    class Meta:
        ordering = ["-received_at", "-id"]
        constraints = [
            models.UniqueConstraint(
                fields=["device", "content_hash"], name="uniq_device_content"
            )
        ]
        indexes = [models.Index(fields=["device", "-received_at"])]

    def __str__(self):
        return f"{self.sender}: {self.body[:40]}"


class PlayerLookup(models.Model):
    """
    Cache of Free Fire player-ID -> nickname lookups read from the top-up site.

    The top-up site (shop2game) is protected by DataDome, so an automated
    lookup only sometimes succeeds. Whatever we do manage to resolve is
    stored here so repeat lookups are instant and survive later blocks.
    """
    player_id = models.CharField(max_length=32, unique=True, db_index=True)
    region = models.CharField(max_length=4, default="dz")
    nickname = models.CharField(max_length=120)
    open_id = models.CharField(max_length=64, blank=True)
    img_url = models.URLField(max_length=300, blank=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-updated_at"]

    def __str__(self):
        return f"{self.player_id} -> {self.nickname}"


class LookupJob(models.Model):
    """
    A queued nickname lookup, run off the request thread by a background
    worker. The page polls its status until it is done or failed; on success
    the nickname is also written to PlayerLookup (the permanent cache).
    """
    STATUS_CHOICES = [("pending", "Pending"), ("done", "Done"), ("failed", "Failed")]

    owner = models.ForeignKey(
        settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name="lookup_jobs"
    )
    player_id = models.CharField(max_length=32, db_index=True)
    region = models.CharField(max_length=4, default="dz")
    status = models.CharField(max_length=10, choices=STATUS_CHOICES, default="pending")
    nickname = models.CharField(max_length=120, blank=True)
    error = models.CharField(max_length=40, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        ordering = ["-created_at"]
        indexes = [models.Index(fields=["owner", "player_id", "-created_at"])]

    def __str__(self):
        return f"{self.player_id} [{self.status}]"
