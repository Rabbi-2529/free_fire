"""Unit tests for OTP/link extraction, rule matching and reply evaluation."""
from django.contrib.auth.models import User
from django.test import TestCase

from messaging.models import ReplyRule, SenderRule
from messaging.parsing import (
    evaluate_reply,
    extract_links,
    extract_otp,
    parse_message,
)


class ExtractLinksTests(TestCase):
    def test_finds_and_dedupes_links(self):
        body = "go https://shop2game.com/a and https://shop2game.com/a again"
        self.assertEqual(extract_links(body), ["https://shop2game.com/a"])

    def test_strips_trailing_punctuation(self):
        self.assertEqual(
            extract_links("open https://x.com/redeem."), ["https://x.com/redeem"]
        )

    def test_no_links(self):
        self.assertEqual(extract_links("just text 1234"), [])


class ExtractOtpTests(TestCase):
    def test_keyword_adjacent_code_preferred(self):
        self.assertEqual(extract_otp("Your code is 483921 today"), "483921")

    def test_bare_code_fallback(self):
        self.assertEqual(extract_otp("620914 is valid"), "620914")

    def test_custom_regex_with_group(self):
        self.assertEqual(extract_otp("ID: FF-77localhost", r"FF-(\d+)"), "77")

    def test_bad_custom_regex_falls_back(self):
        # Unbalanced paren -> re.error -> default detector still finds the code.
        self.assertEqual(extract_otp("code 1234", r"(unclosed"), "1234")

    def test_no_code(self):
        self.assertEqual(extract_otp("no digits here"), "")


class ParseMessageTests(TestCase):
    def test_open_mode_when_no_rules(self):
        parsed = parse_message("Garena", "code 123456 https://x.com/r", [])
        self.assertTrue(parsed["keep"])
        self.assertEqual(parsed["category"], "both")
        self.assertEqual(parsed["otp"], "123456")
        self.assertEqual(parsed["links"], ["https://x.com/r"])

    def test_rules_present_but_none_match_is_ignored(self):
        rule = SenderRule(label="Garena only", sender_contains="Garena")
        parsed = parse_message("4003", "code 1234", [rule])
        self.assertFalse(parsed["keep"])

    def test_matching_rule_otp_only(self):
        rule = SenderRule(label="4003", sender_contains="4003")
        parsed = parse_message("4003", "your code 1234", [rule])
        self.assertTrue(parsed["keep"])
        self.assertEqual(parsed["category"], "otp")
        self.assertIs(parsed["matched_rule"], rule)

    def test_rule_can_disable_link_extraction(self):
        rule = SenderRule(label="no links", sender_contains="X", extract_links=False)
        parsed = parse_message("X", "visit https://x.com code 1234", [rule])
        self.assertEqual(parsed["links"], [])
        self.assertEqual(parsed["category"], "otp")

    def test_link_only_category(self):
        parsed = parse_message("Promo", "visit https://x.com/deal now", [])
        self.assertEqual(parsed["category"], "link")

    def test_other_category(self):
        parsed = parse_message("Mom", "call me back", [])
        self.assertEqual(parsed["category"], "other")


class EvaluateReplyTests(TestCase):
    def setUp(self):
        self.user = User.objects.create_user("owner", password="x")

    def _rule(self, **kw):
        defaults = dict(
            owner=self.user,
            label="Ooredoo 4003",
            sender_contains="4003",
            trigger_regex=r"envoyant\s+([A-Za-z0-9]+)",
            reply_mode="capture",
            capture_group=1,
            target_mode="sender",
        )
        defaults.update(kw)
        return ReplyRule(**defaults)

    def test_captures_keyword_and_replies_to_sender(self):
        decision = evaluate_reply(
            "4003", "Pour confirmer, repondez en envoyant FF100", [self._rule()]
        )
        self.assertIsNotNone(decision)
        self.assertEqual(decision["to"], "4003")
        self.assertEqual(decision["text"], "FF100")

    def test_sender_filter_blocks_other_senders(self):
        decision = evaluate_reply(
            "9999", "repondez en envoyant FF100", [self._rule()]
        )
        self.assertIsNone(decision)

    def test_no_trigger_match_returns_none(self):
        decision = evaluate_reply(
            "4003", "Votre achat a ete effectue avec succes", [self._rule()]
        )
        self.assertIsNone(decision)

    def test_fixed_reply_mode(self):
        rule = self._rule(reply_mode="fixed", reply_text="YES", trigger_regex="confirm")
        decision = evaluate_reply("4003", "please confirm", [rule])
        self.assertEqual(decision["text"], "YES")

    def test_fixed_target_number(self):
        rule = self._rule(target_mode="number", target_number="12345")
        decision = evaluate_reply("4003", "envoyant FF100", [rule])
        self.assertEqual(decision["to"], "12345")

    def test_bad_regex_is_skipped(self):
        bad = self._rule(trigger_regex=r"(unclosed")
        self.assertIsNone(evaluate_reply("4003", "envoyant FF100", [bad]))
