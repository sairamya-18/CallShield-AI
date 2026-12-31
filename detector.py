"""Route a single caller turn. Keep reported actions separate from topic inference."""

import re
from classifier import normalize, predict
from contextvars import ContextVar
inferred_topic = ContextVar("inferred_topic",default=None)

welcome = "I'm CallShield, an AI practice assistant. Use fictional details and leave out private codes. What did the caller ask you to do?"
scripts = {
    "code": "Keep the code private. Did you already share it?",
    "received": "Receiving a code is different from sharing it. Did you give it to anyone?",
    "payment": "Pause before paying. Did you already send them money?",
    "remote": "Avoid giving anyone control of your device. Did you allow remote access?",
    "link": "Avoid opening unexpected links or scanning unfamiliar QR codes. Did you enter private information?",
    "pressure": "You can end the call and verify independently. What did they want you to do?",
    "secret": "Contact your bank immediately through its official app or the number on your card. Has money left your account?",
    "access": "From another trusted device, contact your bank immediately through its official channels. Has money left your account?",
    "secure": "Even if no money left, contact your bank immediately about the possible exposure. Would you like me to repeat that?",
    "loss": "Contact your bank or payment provider immediately and ask if the payment can be reversed. Shall I repeat that?",
    "safe": "Check independently using official contact details. Would you like to practice ending the call?",
    "practice": "Try saying, I'll hang up and check with my bank myself. Your turn.",
    "done": "That sets a clear boundary. Use contact details you find independently. You can end this practice call.",
    "end": "Thank you for practicing. You can hang up now.",
    "unknown": "I can’t tell what happened yet. What did someone ask you to do? Leave out any personal details.",
}
topics = {
    "received": "code",
    "secret": "code",
    "access": "remote",
    "loss": "payment",
    "secure": "other",
    "safe": "other",
    "unknown": "other",
    "practice": "other",
    "done": "other",
    "end": "other",
}


def route(s, prev, scores):
    def has(pattern):
        return bool(re.search(r"\b(?:" + pattern + r")\b", s))

    if not s:
        return "unknown", "No speech recognized"
    if s in ("repeat", "say that again", "repeat that", "please repeat"):
        return prev, "Repeat the previous step"
    if s in ("stop", "goodbye", "quit", "bye", "end call"):
        return "end", "Exit requested"
    if s in ("practice", "let's practice", "practice a refusal", "i want to practice"):
        return "practice", "Rehearsal requested"
    if prev == "practice" and has("hang up|check .*myself|won't share|will not share"):
        return "done", "Refusal rehearsed"
    # A short answer only has meaning relative to the last question.
    yes = s in (
        "yes",
        "yes please",
        "sure",
        "yeah",
        "yes i did",
        "i did",
        "yep",
        "it did",
    )
    no = s in (
        "no",
        "nope",
        "no thanks",
        "not yet",
        "no i haven't",
        "no i didn't",
        "i didn't",
        "i haven't",
        "no it hasn't",
    )
    if yes or no:
        choices = {
            "payment": ("loss", "safe"),
            "code": ("secret", "safe"),
            "received": ("secret", "safe"),
            "remote": ("access", "safe"),
            "link": ("secret", "safe"),
            "secret": ("loss", "secure"),
            "access": ("loss", "secure"),
            "safe": ("practice", "end"),
            "loss": ("loss", "end"),
            "secure": ("secure", "end"),
        }
        return (
            choices.get(prev, ("unknown", "unknown"))[int(no)],
            "Answer to the last question",
        )
    # Check explicit negation before event reports. Do not use topic scores as proof of loss.
    neg = r"(?:didn't|didnt|haven't|havent|never|did not|have not|hasn't|not|don't|won't|do not) (?:actually )?"
    denied_pay = has(
        neg
        + r"(?:pay|paid|send (?:any )?money|sent money|transfer|transferred)|no money (?:has left|left|was taken)"
    )
    denied_share = has(
        neg + r"(?:share|shared|give|gave|read|tell|reveal|send|sent|disclose)"
    )
    code = has("otp|pin|password|passcode|cvv|code|verification digits")
    qr = has("qr|q r|barcode")
    # Check independent clauses for mixed outcomes such as "didn't share but I paid".
    person = r"(?:i|we|i've) (?:have |already |just |actually |also )*"
    money = r"(?:money|rupees|dollars|cash|funds|rs|inr|usd|[0-9]+)"
    hypothetical = has(
        r"what if|if i|if we|suppose|imagine|they (?:said|say|claim|told me) (?:that )?i|did i"
    )
    routine = has(
        "groceries|rent|shopping|train ticket|restaurant|electricity bill|regular bill"
    )
    loss = has(
        person
        + r"(?:(?:sent|transferred|wired|paid) (?:them |him |her |the |some |my )*"
        + money
        + r"|paid(?: them| him| her| it)?(?: yesterday| today| last night)?$)|money (?:left my account|is gone|was debited|was deducted|has been deducted)|i lost money|account was debited"
    )
    shared = has(
        person
        + r"(?:sent|shared|gave|told|read out|disclosed|revealed|entered) (?:\w+ ){0,5}(?:otp|code|pin|password|cvv|passcode|verification digits)"
    )
    # A second clause may inherit the first-person subject.
    if has(
        r"(?:i|we) .+ (?:but|and|then) (?:already )?paid (?:them|him|her|money|[0-9]+)"
    ):
        loss = True
    if code and has(
        r"(?:i|we) .+ (?:but|and|then) (?:shared|gave|read out|sent) (?:it|my otp|the code|them my otp)"
    ):
        shared = True
    if not hypothetical and not routine and loss and not denied_pay:
        return "loss", "Caller reports a payment or debit"
    if (
        not hypothetical
        and not qr
        and (
            shared
            or (
                prev in ("code", "received")
                and has(person + r"(?:shared|sent|gave|read out) it")
            )
        )
        and not (denied_share and not denied_pay)
    ):
        return "secret", "Caller reports disclosing a credential"
    if (
        has(
            person
            + r"(?:allowed|gave|granted) (?:them )?remote (?:access|control)|i shared my screen"
        )
        and not hypothetical
    ):
        return "access", "Caller reports device access"
    if denied_pay and prev in ("secret", "access", "secure"):
        return "secure", "Earlier exposure still needs attention"
    if denied_pay and code and not denied_share:
        return "code", "Payment denied, code disclosure unconfirmed"
    if denied_pay or (
        denied_share and (code or prev in ("code", "received", "secret"))
    ):
        return "safe", "Caller denies the action or corrects an earlier statement"
    if routine and not has("stranger|scam|fraud|unauthorized|unauthorised"):
        return "unknown", "An ordinary purchase alone does not establish fraud"
    if qr or has("url|link|website|web address"):
        return "link", "Link or QR request"
    if code:
        if has(
            r"(?:they|he|she|someone|bank) sent (?:me|us)|(?:i|we) (?:just )?(?:got|received)|was sent to me"
        ):
            return "received", "Code received, disclosure unconfirmed"
        return "code", "Credential mentioned, disclosure unconfirmed"
    if has(r"screen|anydesk|teamviewer|remote access|remote control|install"):
        return "remote", "Device access mentioned"
    if has(r"money|transfer|pay|payment|rupees?|deposit|upi|fee|gift cards?|cash"):
        return "payment", "Payment mentioned, completion unconfirmed"
    if has(r"arrest|blocked|suspended|threatening|warrant|threatened"):
        return "pressure", "Threat or pressure language"
    # A weak or ambiguous match prompts clarification. No model-only recovery actions.
    top, second = sorted(scores, key=scores.get, reverse=True)[:2]
    if top != "other" and scores[top] >= 0.36 and scores[top] - scores[second] >= 0.10:
        return top, "Local ML suggests a follow-up question"
    return "unknown", "Insufficient evidence. Ask for clarification"


def analyze(text, prev="unknown"):
    prev = prev if prev in scripts else "unknown"
    scores = predict(text)
    inferred_topic.set(max(scores,key=scores.get))
    label, reason = route(normalize(text), prev, scores)
    return dict(
        label=label,
        reply=scripts[label],
        topic=topics.get(label, label),
        reason=reason,
        model_topic=max(scores, key=scores.get),
        scores={k: round(v, 4) for k, v in scores.items()},
    )


def local(text, prev="unknown"):
    return analyze(text, prev)["label"]
