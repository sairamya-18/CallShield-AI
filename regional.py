"""Caller-selected guidance and voice. No location inference from accents, currency or numbers."""
import re
from time import perf_counter
from dataclasses import dataclass, replace
from replies import LINES

from classifier import normalize
from context import REPEAT, CONTINUE, conversation_control
from decision_engine import MODE

REGIONS = {"world": "Worldwide", "IN": "India", "US": "United States"}
LANGS = {"en-IN": "Indian English", "en-US": "American English"}
REPORT = {
    "IN": "In India, call one nine three zero promptly to report suspected financial cyber fraud.",
    "US": "In the United States, report the scam at Report Fraud dot F T C dot gov.",
    "world": "Report it to your local fraud reporting service or police.",
}
LINKS = {
    "IN": ("India · 1930 · Cybercrime portal", "https://cybercrime.gov.in/"),
    "US": ("United States · Report fraud to the FTC", "https://reportfraud.ftc.gov/"),
}
REGION = re.compile(r"(?:(?:i am|i'm|i live) in (?:the )?|(?:use|switch to|set region to|guidance for) (?:the )?)?"
                    r"(india|united states(?: of america)?|usa|u s a|u s|us|worldwide|global)(?: guidance)?(?: please)?")
VOICE = re.compile(r"(?:(?:please )?(?:can you |could you )?(?:speak(?: in)?|switch to|use|change (?:the )?voice to) )?"
                   r"(indian|american|us|u s) english(?: voice)?(?: please)?")
VOICE_COMMAND = {"indian":"en-IN","american":"en-US","us":"en-US","u s":"en-US"}


@dataclass(frozen=True)
class Profile:
    region: str = "world"
    locale: str = "en-IN"
    scenario: str = ""
    last: tuple = ()  # IDs of approved reply segments, never the transcript


def settings(s, current):
    v = VOICE.fullmatch(s)
    if v:
        return replace(current, locale=VOICE_COMMAND[v[1]]), "voice"
    r = REGION.fullmatch(s)
    if r:
        code = {"india":"IN", "global":"world","worldwide":"world"}.get(r[1], "US")
        return replace(current, region=code), "region"
    return current, ""


def situation(s, previous):
    if re.search(r"\b(?:i sent money via bank transfer|i shared my otp|they asked for my otp)\b",s):
        return ""
    if re.search(r"\bgift ?cards?\b", s):
        return "gift"
    if re.search(r"\bu ?p ?i\b",s):
        return "upi"
    if re.search(r"\b(?:zelle|venmo|cash app)\b",s):
        return "transfer"
    if re.search(r"\b(?:otp|password|verification code|bank transfer|recruiter|job offer|remote access)\b", s):
        return ""
    return previous


def recovery(region, scenario):
    lead = ("Contact the gift card issuer immediately. Ask for a refund. Keep the card and receipt."
            if scenario=="gift" else
            "Contact your bank or payment app immediately through its official channels. Ask if it can reverse the payment.")
    return lead+" "+REPORT[region]+" Shall I repeat that?"


def direct(action, reply, history, engine, reason, setting="general"):
    updated=list(history)
    if action in MODE:
        updated.append(dict(action=action,setting=setting))
    updated=updated[-engine.status()["memory"]:]
    return dict(mode=MODE.get(action,"ACK"), action=action, reason=reason,
                reply=reply, finished=False, topic="other", steps=len(updated),
                routing="Handled locally. No hosted request.", engine="Local guidance",
                elapsed_ms=0, **engine.status()),updated


def scenario_step(s, profile, history):
    prior=history[-1]["action"] if history else ""
    topic=profile.scenario
    if not topic:
        return None
    def has(p):
        return re.search(r"\b(?:"+p+r")\b",s)
    if s in REPEAT or s in CONTINUE:
        return None
    hypothetical=has(r"what if|suppose|if i|if we|they (?:said|claim|told me) (?:that )?i|did i")
    neg=has(r"didn't|did not|never|haven't|have not|almost|not yet|nearly")
    explicit=has(r"(?:i|we|i've) (?:just |already |have |actually )*(?:paid|wired|sent money|transferred|sent (?:them )?(?:a |the |my )?(?:gift ?card|money|funds|payment|[0-9]+))")
    if not hypothetical and not neg and not has("rent|groceries|regular bill"):
        if topic=="gift" and (has(r"(?:i|we|i've) (?:already |just |have )*(?:gave|shared|sent|read|told|read out|gave out) (?:\w+ ){0,5}(?:codes?|numbers?|digits|pins?)") or
                              (prior=="payment" and has(r"i (?:already )?(?:sent|gave|shared) (?:it|them)"))):
            return "loss",recovery(profile.region,topic)
        if explicit and not has("my otp|my password|verification code|i paid attention|i paid for|i paid a regular"):
            return "loss",recovery(profile.region,topic)
    if has(r"(?:i|we) (?:already |just |have |actually )*(?:gave|told|shared|sent|read out|entered|typed) (?:\w+ ){0,4}(?:pin|verification code|otp|password)") and not neg and not hypothetical:
        return "secret","Contact your bank immediately through its official app or the number on your card. Has money left your account?"
    if prior=="practice" and has(r"i won't (?:pay|send|enter|share)|i will not (?:pay|send|enter|share)|hang up|independently|verify it myself"):
        return "done","That sets a clear boundary. Check with the organization using contact details you find yourself."
    if topic=="upi" and prior=="code" and re.fullmatch(
            r"(?:yes )?i (?:just |already |did )?(?:entered|typed|keyed in|put in|shared|gave|sent) (?:it|that|the pin|my pin)(?: to them)?",s):
        return "secret","Contact your bank immediately through its official app or the number on your card. Has money left your account?"
    if topic=="gift" and prior=="payment" and re.fullmatch(
            r"(?:no )?i (?:haven't|have not|didn't|did not|never) (?:given|shared|sent|read|give|share|send|show|tell|told)(?: them)?(?: the| my)?(?: gift card| card)?(?: number| code| pin| numbers| codes| it| anything)?",s):
        return "safe","Keep the card details private. Would you like to practice ending the call?"
    if has("practice|rehearse|role play|simulate") or has("lost money|money was deducted|money left my account|account was debited"):
        return None
    if topic=="gift" and has(r"gift ?cards?") and has("birthday|present|for my friend|for my sister|for my brother") and not has("caller|threat|tax|irs|stranger|scam"):
        return "unknown","Did someone ask for the number on the card? Leave out the number itself."
    if topic=="gift" and has(r"gift ?cards?") and has(r"i (?:already |just )?(?:bought|purchased|got)") and not hypothetical and not neg:
        return "payment","Keep the card and receipt. Did you already give the caller the card number or PIN?"
    if topic=="gift" and has("gift ?cards?") and not has("otp|password|account was debited|lost money"):
        if not has("irs|i r s|tax|police|caller|ask|asked|want|wants|demand|requested|send|pay|told|threat|scam"):
            return "unknown","What did the caller ask you to do with the gift card?"
        warning=("The I R S never demands gift cards." if has("irs|i r s") else "Keep gift card numbers private.")
        return "payment",warning+" Did you already give the caller the card number or PIN?"
    if topic=="upi" and has(r"u ?p ?i") and has("receive|refund|accept|cashback|collect") and has("pin|p i n|scan|qr"):
        if not has("i entered|i shared|i gave|i sent|i typed|money left|debited|deducted"):
            return "code","You don't need a U P I PIN to receive money. Did you enter or share your PIN?"
    if topic=="transfer" and has("zelle|venmo|cash app") and has("ask|asked|want|wants|told|demand|requested|requesting|safe account"):
        if not has("otp|password|code|debited|deducted|remote access"):
            return "payment","Pause and verify the request independently. Did you send money through the app?"
    return None


def next_step(prior, profile, setting):
    if prior=="loss":
        tip="gift_next" if profile.scenario=="gift" else "loss_next"
        if profile.last==(profile.region,"again"):
            return [tip,"again"]
        return [tip,profile.region,"again"]
    if prior in {"secret","secure","access"}:
        return [{"secret":"secret_next","access":"access","secure":"secure_next"}[prior]]
    if prior=="practice":
        return ["practice_help"]
    if prior=="safe":
        return ["verify_bank" if setting=="bank" else "verify"]
    if prior in {"code","received","payment","link","remote"}:
        if profile.scenario=="gift" and prior=="payment":return ["gift"]
        return [{"code":"code_again","received":"code_again","payment":"payment_again",
                 "link":"link","remote":"remote"}[prior]]
    return ["unsure"]


def question(s, profile, history):
    """Handle whole questions only. Mixed reports still reach the exposure checks."""
    prior=history[-1]["action"] if history else ""
    setting=history[-1]["setting"] if history else "general"
    match=lambda pattern: re.fullmatch(pattern,s)
    if s in REPEAT and profile.last:
        return list(profile.last)
    if match(r"(?:hi|hello|hey)(?: there| callshield| call shield)?"):
        return ["status" if history else "hello"]
    if match(r"(?:what(?:'s| is)|what does) (?:an? )?(?:otp|one time code)(?: mean| stand for)?"):
        return ["otp_meaning"]
    if match(r"(?:will|can|could) i (?:ever )?get (?:my|the) money back|can they refund me|is (?:a )?refund possible"):
        return ["no_promise"]
    if match(r"(?:can|could|will) you (?:call (?:my|the) bank|report (?:this|it)|file a report)(?: for me)?"):
        return ["cannot_act",profile.region] if prior=="loss" else ["cannot_act"]
    if match(r"how (?:do|can|should) i (?:check|confirm|verify|contact|reach)(?: it| this| that| them| (?:my|the) bank| (?:if|whether) (?:it is|it's|they are) (?:real|legit|genuine))?(?: safely)?"):
        return ["verify_bank" if setting=="bank" or "bank" in s else "verify"]
    if prior in {"code","received"} and match(r"(?:yes )?i (?:just |already )?told (?:them|him|her|the caller)"):
        return ["told"]
    if match(r"(?:can|should|could|shall|may) i (?:share|give|send|tell|read out)(?: them| him| her)? (?:it|(?:my |the |a |an )?(?:code|otp|verification code))(?: (?:with|to) (?:them|him|her|the caller))?"):
        if prior in {"code","received","secret"} or re.search(r"\b(?:code|otp)\b",s):
            return ["ask_code"]
        if profile.scenario=="gift":
            return ["why_gift"]
    if match(r"why (?:can't|cant|shouldn't|shouldnt|mustn't|mustnt|should not|can not) i (?:share|give|send|tell|read out)(?: them| him| her)? (?:it|(?:my |the |a )?(?:code|otp|verification code))"):
        return ["why_code"]
    if match(r"how (?:do|can) i (?:know|tell) (?:if|whether) (?:it is|it's|this is|that is) (?:a )?(?:scam|fraud|real|legit)"):
        s="is this a scam"
    if match(r"(?:is (?:this|it|that) (?:really )?(?:a )?(?:scam|fraud|real|safe|legit)|can i trust (?:them|him|her)|why(?: is (?:this|it|that) (?:a )?(?:scam|risky|dangerous)| not| shouldn't i (?:share|pay|click|do)(?: it| my otp| the code)?)?)"):
        if prior in {"code","received","secret","payment","link","access","remote","loss","safe"}:
            kind={"code":"why_code","received":"why_code","secret":"why_code","payment":"why_payment",
                  "link":"why_link","access":"why_remote","remote":"why_remote","loss":"why_payment"}
            if prior=="safe":
                prior=next((h["action"] for h in reversed(history[:-1]) if h["action"] in kind),prior)
            key={"upi":"why_upi","gift":"why_gift","transfer":"why_payment"}.get(profile.scenario,kind.get(prior))
            if key:
                return [key] if s.startswith("why") else ["what_scam",key]
        return ["no_certainty"]
    if match(r"(?:how|where) (?:do|can|should) i (?:report|complain about)(?: it| this| the scam| fraud)?"):
        return [profile.region]
    if s in CONTINUE or match(r"(?:so |okay )?(?:what (?:can|do|should) i do(?: next| now)?|help(?: me)?|i need help|what else|what do i say|please help me)"):
        if not history:
            return ["help"]
        steps=next_step(prior,profile,setting)
        if any(w in s for w in ("scared","worried","frightened")):
            return ["scared"]+(["code"] if steps[0]=="code_again" else steps[:1])
        return steps
    if match(r"(?:i am|i'm|im) (?:really |so |very )?(?:panicking|nervous|scared|worried|afraid|frightened)"):
        return ["scared"]+(["code"] if prior in {"code","received"} else next_step(prior,profile,setting)[:1])
    if match(r"(?:i'm |i am |im )?not sure|i (?:don't|do not) (?:know|remember|understand)"):
        return ["understand", "verify_bank" if setting=="bank" else "verify"] if history else ["unsure"]
    return None


def wording(out, s, history, updated, profile):
    prior=history[-1]["action"] if history else ""
    setting=updated[-1]["setting"] if updated else "general"
    topic=profile.scenario
    action=out["action"]
    if action=="end":
        return ["end" if "thank" in s else "bye"]
    if action=="ack":
        return ["plan" if "check" in s or "verify" in s else "ack"]
    if action=="loss":
        if prior=="loss" and profile.last and s in {"yes","yes please","sure","yeah","yep"}:
            return list(profile.last)
        return ["gift_loss" if topic=="gift" else "loss",profile.region,"again"]
    if action=="safe":
        if topic=="gift":return ["gift_safe"]
        return [{"code":"safe_code","received":"safe_code","payment":"safe_money","link":"safe_link"}.get(prior,"safe")]
    if action=="practice":
        if prior=="practice":return ["practice_help"]
        if topic:return ["practice_"+topic]
        return [{"employment":"practice_job","bank":"practice_bank"}.get(setting,"practice")]
    if action=="unknown":
        if out["reason"]=="What was shared is unclear.":return ["unclear"]
        if topic=="gift" and "gift" in s:return ["gift_ask"]
        if "prize" in s or "lottery" in s:return ["prize"]
        if prior=="unknown" and setting=="general":return ["unsure"]
        return [setting if setting in {"bank","delivery","employment","impersonation"} else "unknown"]
    if action=="code":
        if topic=="upi":return ["upi"]
        if prior in {"code","received"}:
            return ["pressure_code" if PRESSURE.search(s) else "code_again"]
        return ["bank_code" if setting=="bank" else "code"]
    if action=="payment":
        if topic=="gift":return ["irs" if "irs" in s else "gift"]
        if topic=="transfer":return ["transfer"]
        if setting=="employment":return ["job_fee"]
        if prior=="payment":return ["pressure_money" if PRESSURE.search(s) else "payment_again"]
    if action=="link" and re.search(r"\b(?:clicked|opened|tapped|visited)\b",s):return ["clicked"]
    return [action if action in LINES else "unknown"]


PRESSURE = re.compile(r"\b(?:rush\w*|pressur\w*|forc\w*|threat\w*|urgent\w*|hurry|right now)\b")


# Treat an answer about a debit separately from the model's broad payment topic.
# These are whole utterances. A number or the word "money" alone proves nothing.
_DEBIT = r"(?:deducted|debited|taken(?: out)?|withdrawn|transferred|removed|stolen|lost)"
_FUNDS = (r"(?:(?:the |my |some |some of my |any |all my |the entire )?"
          r"(?:money|amount|funds|cash|balance)|(?:rs |inr )?[0-9]+(?: rupees| dollars)?)")
_ACCOUNT = r"(?:(?:my|the) (?:bank )?account|my card|my balance)"
_WHERE = rf"(?: (?:from|out of|in) {_ACCOUNT})?"
_WHEN = r"(?: (?:today|yesterday|just now|already|earlier|last night|now))?"
_PREFIX = r"(?:(?:yes|yeah|yep|actually|now|i checked|i checked my account|just checked|i can see|i see)(?: and| that)? ){0,3}"
_HAS = r"(?:(?:was|were|is|are|got|has been|have been|had been|has|have) )?"
_DEBIT_REPORT = re.compile(
    rf"{_PREFIX}(?:{_FUNDS} {_HAS}(?:already |just )?{_DEBIT}{_WHERE}"
    rf"|{_ACCOUNT} {_HAS}(?:just )?(?:debited|charged)(?: (?:for|by|with) {_FUNDS})?"
    rf"|(?:they|someone|he|she|the caller) (?:have |has |just |already )*(?:took|stole|withdrew|deducted|debited|taken|withdrawn|stolen|transferred) {_FUNDS}{_WHERE}"
    rf"|{_FUNDS} (?:has |have )?left {_ACCOUNT}|{_FUNDS} (?:is|was|has) gone"
    rf"|i (?:just |already |have )*lost {_FUNDS}|i (?:can )?see (?:an? )?(?:unauthorized|unauthorised) (?:payment|transaction|debit)){_WHEN}"
)
_NO_DEBIT = re.compile(
    rf"(?:(?:no|nope|actually|i checked|i checked and|so far) ){{0,2}}"
    rf"(?:(?:no (?:money|funds|amount|payment|cash)|nothing) {_HAS}(?:{_DEBIT}{_WHERE}|left(?: {_ACCOUNT})?)"
    rf"|(?:{_FUNDS}|{_ACCOUNT}|it|anything) (?:was not|were not|is not|has not been|have not been|hasn't been|hasnt been|haven't been|wasn't|wasnt|isn't|never got|never) {_DEBIT}{_WHERE}"
    rf"|(?:nothing|no money) (?:has |have )?left {_ACCOUNT}"
    rf"|i (?:didn't|didnt|did not|haven't|havent|have not|never) (?:lose|lost|send|sent|pay|paid|transfer|transferred) (?:any |the )?(?:money|funds|anything)"
    rf"|no (?:deduction|debit|loss|money|transactions?))"
    r"(?: yet| so far| as of now| today)?"
)
_UNSURE = re.compile(
    r"\b(?:what if|whether|suppose|if|maybe|possibly|might|could|probably|not sure|unsure|"
    r"i think|i guess|i don't know|i dont know|i do not know|no idea|i haven't checked|"
    r"i have not checked|they (?:said|say|claimed|claim|told me)|(?:caller|he|she) (?:said|says|told me)|"
    r"message says|text says|got a message)\b"
)


def debit_answer(s, prior):
    """Return a scoped interpretation, leaving unrelated turns to normal routing."""
    if prior not in {'secret','access','secure'}:
        return None
    # A later contrast can correct an initial statement. Avoid treating someone
    # else's claim or a hypothetical as the caller's observation.
    clause = re.split(r"\b(?:but|however|actually now)\b",s)[-1].strip()
    if _NO_DEBIT.fullmatch(clause):
        return 'secure'
    if _DEBIT_REPORT.fullmatch(clause):
        return 'loss'
    if prior in {'secret','access'} and re.fullmatch(
        r"(?:yes |yeah )?(?:it (?:was|got|has been) (?:deducted|debited|taken)|"
        r"it has|it was|it left|it has left|they did|it did)",s):
        return 'loss'
    if prior in {'secret','access'} and re.fullmatch(
        r"(?:no )?(?:it hasn't|it has not|it did not|it didn't|it didnt|it was not|it wasn't|not yet|nothing yet)",s):
        return 'secure'
    if prior in {'secret','access'} and (
        re.fullmatch(r"(?:i am |i'm |im )?(?:not sure|unsure|i don't know|i dont know|i do not know|no idea|i haven't checked(?: yet)?|i have not checked(?: yet)?)",s)
        or (_UNSURE.search(s) and re.search(r"\b(?:money|payment|debit\w*|deduct\w*|funds|withdraw\w*|amount|paid|left|balance|it)\b",s))
        or re.match(r"^(?:did|has|was|is|can|will|could|would) (?:the |any |my )?(?:money|funds|amount|payment|balance|account|they)\b",s)):
        return 'check'
    return None


def check_again(prior, profile):
    if prior=='access':
        return ['access']
    return ['secret' if profile.last==('secret_next',) else 'secret_next']


# Match a self-reported location and a complete question, never a country
# mentioned in a caller's story. Keep the unresolved recovery step in memory.
_HELP = re.compile(
    r"(?:(?:actually|okay|ok|well|so|please) )*"
    r"(?:(?:i am|i'm|im|i live) (?:currently )?in (?:the )?"
    r"(india|united states(?: of america)?|usa|u s a|u s|us)(?: now)?(?: and)? )?"
    r"(?:what to do|what (?:do|can|should) i do|(?:which|what) (?:phone |helpline )?number (?:to|(?:should|can|do) i) (?:call|dial)"
    r"|who (?:do|can|should) i call|how (?:do|can|should) i report (?:it|this|the fraud)|what(?:'s| is) the (?:helpline|number|helpline number))"
    r"(?: now| next| please)?")

async def respond(engine,text,history,profile):
    start=perf_counter()
    s=normalize(text)
    s=re.sub(r"\bi r s\b","irs",s)
    s=re.sub(r"\bp i n\b","pin",s)
    s=re.sub(r"\bu p i\b","upi",s)
    prior=history[-1]["action"] if history else ""
    adjusted,control=settings(s,profile)
    aside=question(s,profile,history)
    # Preserve stand-alone plans, thanks and acknowledgements.
    control_reply=conversation_control(text,prior)
    debit=None if control_reply or s in REPEAT else debit_answer(s,prior)
    setting=history[-1]["setting"] if history else "general"
    help_request=_HELP.fullmatch(s)
    if help_request and prior in {"loss","secret","secure","access"}:
        if help_request[1]:
            adjusted,_=settings(help_request[1],profile)
        out,updated=direct("answer","",history,engine,"Reporting question during recovery.")
        out.update(mode="RECOVER",engine="Local recovery guidance")
        if re.search(r"\bwhat (?:to|(?:can|should|do) i) do\b",s):
            keys=next_step(prior,adjusted,setting)
            if help_request[1] and adjusted.region not in keys:
                keys=[adjusted.region]+keys
        elif adjusted.region=="world":
            keys=["report_country"]
        else:
            keys=[adjusted.region,"again"]
    elif control:
        keys=[adjusted.locale if control=="voice" else "region_"+adjusted.region]
        if control=="region" and (prior=="loss" or profile.last==("report_country",)):
            # The bank/issuer step was already given. Add only the new local information.
            keys=[adjusted.region,"again"]
        out,updated=direct(control,"",history,engine,"Preference updated. Conversation kept.")
        if control=="region" and (prior=="loss" or profile.last==("report_country",)):out["mode"]="RECOVER"
    elif debit in {"secure","loss"}:
        reason=("Caller reports a debit." if debit=="loss" else
                "Caller reports no debit. Keep the earlier exposure in view.")
        out,updated=direct(debit,"",history,engine,reason,setting)
        keys=wording(out,s,history,updated,adjusted)
    elif debit=="check":
        keys=check_again(prior,profile)
        out,updated=direct("answer","",history,engine,"Debit is unconfirmed. Keep the question open.")
        out["mode"]="RECOVER"
    elif aside:
        keys=aside
        out,updated=direct("answer","",history,engine,"Answered the question and kept the earlier step.")
        out["mode"]=MODE.get(prior,"CLARIFY")
        if s in REPEAT and prior:out["action"]=prior
    else:
        adjusted=replace(profile,scenario=situation(s,profile.scenario))
        special=None if control_reply else scenario_step(s,adjusted,history)
        if not special and prior in {"code","received","link","payment","remote"} and s in {
                "no i didnt","i didnt","no i havent","i havent","no i did not","no i have not"}:
            special=("safe","")
        if not special and prior=="link" and re.fullmatch(r"(?:yes )?i (?:just |already )?(?:clicked|tapped|opened)(?: on)? (?:it|that|the link)",s):
            special=("link","")
        if not special and prior in {"code","received","payment"} and PRESSURE.search(s) and re.fullmatch(
            r"(?:they|he|she|the caller)(?: are| is|'re|'s| keep| keeps)? (?:still )?(?:rushing|pressuring|forcing|threatening) me(?: to hurry| right now)?",s):
            special=("payment" if prior=="payment" else "code","")
        if special:
            action,_=special
            setting=history[-1]["setting"] if history else "general"
            if adjusted.scenario:setting="impersonation" if adjusted.scenario=="gift" else "bank"
            out,updated=direct(action,"",history,engine,"Follow-up based on the reported request.",setting)
        else:
            out,updated=await engine.reply(text,history)
        if (prior in {"secret","access"} and out["action"] in
                {"unknown","payment","pressure","safe","code","received","link","remote"}):
            # A fallback topic label cannot undo an exposure, prove a payment
            # or establish that no money left. Keep the same yes/no question.
            keys=check_again(prior,profile)
            if out["action"] in {"link","remote"}:
                keys=["why_"+out["action"]]+keys
            if out["action"]=="payment" and re.search(r"\b(?:ask|asked|asking|want|wants|demand|demanding)\b",s):
                keys=["why_payment"]+keys
            adjusted=profile
            out.update(mode="RECOVER",action="answer",steps=len(history),
                       reason="Earlier exposure retained. A debit is still unconfirmed.")
            updated=list(history)
        else:
            keys=wording(out,s,history,updated,adjusted)
        if not history and out["mode"]=="CLARIFY" and ("one step at a time" in out["reply"] or re.search(r"\b(?:afraid|scared|panicking|worried|frightened)\b",s)):
            keys.insert(0,"scared")
    if out["finished"]:
        adjusted=Profile()
    elif out["action"] not in {"ack","voice"} and not (control=="region" and prior!="loss"):
        adjusted=replace(adjusted,last=tuple(keys))
    link=LINKS.get(adjusted.region) if adjusted.region in keys else None
    out.update(reply=" ".join(LINES[k] for k in keys), clips=keys, region=adjusted.region,
               locale=adjusted.locale,resource=link,elapsed_ms=round((perf_counter()-start)*1000,1))
    return out,updated,adjusted


async def _test_recovery():
    """Run 'python regional.py' for local regression checks. No credentials or calls."""
    from context import Engine
    engine=Engine('')
    async def walk(lines):
        history=[]
        profile=Profile()
        results=[]
        for text in lines:
            reply,history,profile=await respond(engine,text,history,profile)
            results.append(reply)
        return results
    opening=['Someone called me from my bank','They asked for my OTP','I already shared it']
    for line in ['Yes, money was deducted.', 'My money got deducted', 'Yes money deducted',
                 'Money has been debited','Yes they deducted money', 'They took my money',
                 'No, but money was taken','Yes']:
        steps=await walk(opening+[line,"I'm in India","What should I do now?","Thank you"])
        assert [r['mode'] for r in steps]==['CLARIFY','PREVENT']+['RECOVER']*4+[None], line
        assert steps[3]['action']=='loss' and steps[4]['clips']==['IN','again'],line
        assert steps[5]['clips']==['loss_next','again'] and steps[6]['finished'],line
    for line in ['No','No money was deducted','Money was not deducted',
                 "It wasn't taken",'Nothing left my account']:
        steps=await walk(opening+[line])
        assert steps[-1]['action']=='secure' and steps[-1]['mode']=='RECOVER',line
    for line in ["I'm not sure",'I have not checked yet','They said money was deducted',
                 'Was money deducted?', 'I do not know if money was deducted', 'I have to check']:
        steps=await walk(opening+[line,'Yes'])
        assert steps[-2]['mode']=='RECOVER' and steps[-2]['action']=='answer',line
        assert steps[-1]['action']=='loss',line
    steps=await walk(opening+["ok ill check","No","thanks"])
    assert [r['action'] for r in steps[-3:]]==['ack','secure','end']
    print('PASS - recovery follow-ups, India guidance and conversation controls. No call was made.')


if __name__=='__main__':
    import asyncio
    asyncio.run(_test_recovery())
