"""Action-level regressions. These are hand-selected development examples."""

from unittest import TestCase
from detector import local

cases = [
    ("receiving", "They sent me an OTP", "received"),
    ("disclosing", "I sent them my OTP", "secret"),
    ("negation", "I haven't paid", "safe"),
    ("routine", "I paid yesterday for groceries", "unknown"),
    ("correction", "I already paid|Sorry, I didn't pay", "loss|safe"),
    ("mixed", "I did not pay but I gave him my pin", "secret"),
    ("mixed_short", "I did not send money but gave my OTP", "secret"),
    ("later_loss", "I never shared my OTP but I sent money", "loss"),
    ("both", "I shared my OTP and paid 500", "loss"),
    ("shared_it", "I received an OTP and shared it", "secret"),
    ("qr", "They sent me a QR code", "link"),
    ("spoken", "The agent wants my O T P", "code"),
    ("remote", "Someone asked for remote access|yes|no", "remote|access|secure"),
    ("debit", "My account was debited", "loss"),
    ("reported", "They said I already paid", "unknown"),
    ("hypothetical", "What if I sent money", "payment"),
    ("unclear", "yes", "unknown"),
    (
        "refusal",
        "They asked for my OTP|No|Yes|I will hang up",
        "code|safe|practice|done",
    ),
    (
        "private",
        "They sent me an OTP|Yes|No money has left my account",
        "received|secret|secure",
    ),
    ("payment", "They asked for payment|Yes|repeat|No", "payment|loss|loss|end"),
    ("rehearse", "practice|I will check with my bank myself", "practice|done"),
    ("noise", "", "unknown"),
]


class Actions(TestCase):
    pass


def check(turns, steps):
    def test(self):
        state = "unknown"
        self.assertEqual(len(turns), len(steps))
        for turn, want in zip(turns, steps):
            state = local(turn, state)
            self.assertEqual(state, want, turn)

    return test


for name, text, expected in cases:
    setattr(Actions, "test_" + name, check(text.split("|"), expected.split("|")))
