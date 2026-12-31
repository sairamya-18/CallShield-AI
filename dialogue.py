"""Normalize final transcripts without changing what appears on the dashboard."""
import re
from dataclasses import replace
from classifier import normalize
from context import Engine, REPEAT
from regional import Profile, respond, REGIONS, direct
from replies import LINES
from decision_engine import MODE

# Only enable binary input for an outstanding, explicit yes/no question.
BINARY={'code','received','payment','remote','link','secret','access','safe','secure','loss'}
SHORT_YES=re.compile(r"(?:(?:yes|yeah|yup|yep|yea|yah|ya|yesd|haan|han)(?: (?:yes|yeah|yep)){0,2}(?: please| i did| i have| i do| it did| it has| i would| that's right)?|i did|i have|affirmative)")
SHORT_NO=re.compile(r"(?:(?:no|nope|nah|nahi)(?: (?:no|nope)){0,2}(?: please| i didn't| i did not| i didnt| i haven't| i have not| i havent| it didn't| it hasn't| not yet)?|i didn't|i didnt|i did not|i haven't|i havent|i have not|negative)")
DEVICE=re.compile(r"\b(?:remote (?:desktop|access|control|support)|any ?desk|team ?viewer|quick assist|screen ?shar\w*|shar\w* (?:my |the |your )?screen|control (?:of )?(?:my |the |your )?(?:device|phone|laptop|computer)|install\w* (?:an? |the )?(?:app|software|program)|access (?:to )?(?:my |the |your )?(?:device|phone|laptop|computer))\b")
AMBIGUOUS={'know','now','nose','nice','noise','yesterday','s','y','hmm','um','uh','i see','yes no','no yes','i guess','well','hello there'}
REASK={'code':'code_again','received':'received','payment':'payment_again','secret':'secret_next',
       'access':'access','link':'link','remote':'remote','safe':'safe','secure':'secure_next','loss':'again'}
_NUMBER_WORDS=(r"zero|oh|one|two|three|four|five|six|seven|eight|nine|double|triple|"
               r"ten|eleven|twelve|thirteen|fourteen|fifteen|sixteen|seventeen|eighteen|nineteen|"
               r"twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred|thousand|lakh")
_SPOKEN_NUM=re.compile(r"\b(?:(?:"+_NUMBER_WORDS+r")\b[\s,.-]*){2,}",re.I)
_PRIVATE=re.compile(r"\b(?:my name is|my (?:bank )?account (?:number|no)|my address is|my email is|"
                    r"my phone number|(?:password|pin|otp|passcode|secret code|verification code) (?:is|was|equals))\b",re.I)


def display_text(raw):
    """Best effort only. Keep real names, credentials and account details out of test calls."""
    text=' '.join(raw.split())
    # Suppress the entire utterance for common credential and contact patterns.
    if (re.search(r'\d|@|https?://|www\.|\b(?:dot com|at gmail)\b',text,re.I)
            or _PRIVATE.search(normalize(text)) or _SPOKEN_NUM.search(text)):
        return '[Hidden because this may contain private details]'
    return text


# Match the entire utterance. Do not discard a disclosure after "no thanks, but...".
_BYE=re.compile(
    r"(?:(?:ok|okay|o k|alright|all right|fine|well|no|nope|thanks|thank you|thankyou|please) ){0,5}"
    r"(?:bye(?: bye)?|good ?bye|stop(?: the call)?|end (?:the |this )?call|hang up please|"
    r"that's all|thats all|that is all|i'm done|i am done|nothing else|no more help)"
    r"(?: (?:now|please|thanks|thank you|bye|goodbye|take care)){0,3}"
)
_DECLINE=re.compile(
    r"(?:(?:ok|okay|o k|alright) )?(?:no|nope)(?: no)? "
    r"(?:thank you|thank u|thankyou|thanks|thx)(?: so much| very much| for your help)?"
)
_DONT_REPEAT=re.compile(
    r"(?:no |nope )?(?:no need(?: to repeat(?: that| it)?)?|don't repeat(?: that| it)?|"
    r"do not repeat(?: that| it)?|i got it|i understood|that's enough)(?: thanks| thank you)?"
)


# Accept an unambiguous denial even with a pressure preface or a repeated
# correction. Never drop arbitrary trailing words such as a report of loss.
_GIFT_DENIAL = re.compile(
    r"(?:(?:but )?(?:they|he|she)(?: are| is|'re|'s| keep| keeps)? "
    r"(?:insisting|asking|pressuring me|demanding)(?: that i give| that i share| me to share it| me to give it)? "
    r"(?:but |and )?)?"
    r"(?:no |but |no but )?(?:i said |i told you )?i (?:actually |really |still )?"
    r"(?:didn't|didnt|did not|haven't|havent|have not|never) "
    r"(?:give|given|send|sent|share|shared|tell|told|read|read out|show|shown)"
    r"(?: them| him| her)?(?: the| my| any)?(?: gift card| card)?"
    r"(?: numbers?| codes?| pin| details| digits| it| anything| them)?"
    r"(?: to them| to him| to her| with them| with him| with her| to the caller)?"
    r"(?: can't you understand| can you understand| i already told you)?"
    r"(?: i (?:didn't|didnt|did not|never)(?: give| send| share)?(?: it)?)?"
)
_SIGNOFF = re.compile(
    r"(?:(?:ok|okay|alright|thanks|thank you) )?"
    r"(?:(?:i'm|im|i am) (?:going to|gonna|about to) |i'll |ill |i will )"
    r"(?:hang up|disconnect|end (?:this|the) call)(?: now)? "
    r"(?:bye(?: bye)?|good ?bye|thanks|thank you)(?: take care)?"
    r"|(?:(?:ok|okay) )?(?:i'm|im|i am) hanging up(?: now)? (?:bye|good ?bye)"
)


def exit_text(text,prior):
    # Preserve non-English letters, numbers and extra words in mixed turns.
    s=re.sub(r"[^\w']+", " ", text.casefold().replace("’","'")).strip()
    if _BYE.fullmatch(s) or _SIGNOFF.fullmatch(s):
        return 'bye'
    if prior in {'secure','loss','safe'} and _DONT_REPEAT.fullmatch(s):
        return 'thanks'
    if _DECLINE.fullmatch(s):
        # Distinguish "No" to the disclosure check from declining the repeat offer.
        return 'no' if prior in {'code','received','link','remote','payment','access','secret'} else 'thanks'
    return None


def clean_input(text, prior):
    # Keep the original ASR result separate from the text used for routing.
    control=exit_text(text,prior)
    if control:
        return control
    s=normalize(text)
    if prior in BINARY:
        if SHORT_YES.fullmatch(s):
            return 'yes'
        if SHORT_NO.fullmatch(s):
            return 'no'
        if prior in {'code','received'}:
            if re.fullmatch(r"(?:yes |yeah )?i (?:did |already |just )?(?:share|shared|give|gave|tell|told|send|sent|read)(?: it)?(?: to them| with them| them)?",s):
                return 'yes'
            if re.fullmatch(r"(?:no )?i (?:didn't|did not|didnt|haven't|haven't yet|have not|never) (?:share|shared|give|gave|tell|send|sent|read)(?: it)?(?: to them| with them| them)?",s):
                return 'no'
    # Normalize only recognizable letter sequences, never infer a code from "it".
    return re.sub(r"\b(?:oh|o|zero)[ .-]*(?:tee|tea|t)[ .-]*(?:pee|pea|p)\b", "OTP",text,flags=re.I)


def unclear(out,history,profile):
    prior=history[-1]['action'] if history else ''
    if prior in BINARY:
        key=REASK[prior]
        if prior=='payment' and profile.scenario=='gift':
            key='gift'
        elif prior=='code' and profile.scenario=='upi':
            key='upi'
        elif prior=='safe' and profile.last and profile.last[-1] in ('safe_code','safe_link','safe_money','gift_safe'):
            key=profile.last[-1]
        elif prior=='loss' and profile.last:
            # Keep the original material available for "yes, repeat".
            key='again'
        mode=MODE[prior]
    else:
        key='practice_help' if prior=='practice' else 'unsure'
        mode='PRACTICE' if prior=='practice' else 'CLARIFY'
    out.update(action='answer',mode=mode,clips=[key],reply=LINES[key],steps=len(history),
               finished=False,reason='Unclear reply. Keeping the earlier question.',resource=None,
               region=profile.region,locale=profile.locale)
    if key=='code_again' and profile.last==('code_again',):
        key='code'
        out.update(clips=[key],reply=LINES[key])
    return out,history,profile if prior in {'secure','loss'} else replace(profile,last=(key,))


def expects_choice(history):
    return bool(history and history[-1]['action'] in BINARY)


async def phone_reply(engine, speech, history, profile):
    """Keep the outstanding OTP question when the caller repeats the bank context."""
    old = history[-1] if history else {}
    prior=old.get('action','')
    routed=clean_input(speech,prior)
    gift_question=profile.scenario=='gift' and prior in ('payment','safe')
    if gift_question:
        # A separate affirmative disclosure overrides a denial about another detail.
        parts=re.split(r"\b(?:but|however|except|though|instead|and)\b",normalize(speech))
        if len(parts)>1 and _GIFT_DENIAL.fullmatch(parts[0].strip()):
            later=parts[-1].strip()
            if re.fullmatch(r"i (?:actually |already |just )?(?:gave|shared|sent|read out|told) (?:them )?(?:(?:the|my|a) )?(?:gift card |card )?(?:pin|code|number|numbers|digits)(?: with them| to them)?",later):
                routed=later
    denied=gift_question and _GIFT_DENIAL.fullmatch(normalize(speech))
    if denied and prior=='safe':
        return local("I understand. You kept the card details private. Would you like to practice saying no?",'ACK','ack'),history,profile
    if denied:
        routed='no'
    out, updated, next_profile = await respond(engine,routed,history,profile)
    if out['finished']:
        return out,updated,next_profile
    if denied and out['action']=='safe':
        out['reply']="I hear you. You kept the card details private. Want to practice ending the call?"
    if gift_question and prior=='payment' and out['action']=='answer' and out['clips']==['gift'] and profile.last==('gift',):
        out['reply']="I may have misheard. Did you share the card details? Say yes or press one, or say no or press two."
    words=normalize(speech)
    if (not history and out['action']=='remote' and not DEVICE.search(words)
            and re.search(r"\bremote (?:position|role|job|work|vacancy)\b",words)
            and not re.search(r"\b(?:access|install|control|download|share|connect)\b",words)):
        out.update(mode='CLARIFY',action='unknown',reply=LINES['employment'],clips=['employment'],
                   reason='Remote work mentioned without device access.')
        return out,[dict(action='unknown',setting='employment')],replace(profile,last=('employment',))
    if not history and out['action']=='unknown' and out['clips']==['employment']:
        return out,updated,next_profile
    # A weak ML topic guess is not enough to claim remote control was requested.
    if (words not in REPEAT and
            (((out['action']=='remote' or 'why_remote' in out['clips']) and not DEVICE.search(words)
              and prior not in {'access','remote'} and out['action']!='end') or
             (out['action']=='unknown' and prior in BINARY) or
             (words in AMBIGUOUS and out['action'] not in {'secret','loss','access','end'}) or
             (prior not in BINARY and (SHORT_YES.fullmatch(words) or SHORT_NO.fullmatch(words))
              and not out['finished']))):
        return unclear(out,history,profile)
    if out['action']=='unknown' and out['clips']==['bank'] and words not in REPEAT:
        if profile.last==('bank',):
            out.update(clips=['unsure'],reply=LINES['unsure'])
            next_profile=replace(next_profile,last=('unsure',))
    return out,updated,next_profile


# Each practice check is a visible coaching cue, never a probability of fraud.
SCENES = {
    'screen': "A caller says you must share your screen to get a refund.",
    'job': "A recruiter says you have one minute to pay an interview fee.",
    'gift': "A caller demands gift cards to cancel a fine.",
    'upi': "Someone says you must enter your UPI PIN to receive money.",
    'money': "A caller tells you to move money to a so-called safe account.",
    'link': "A courier says you must open a text link or lose your package.",
    'code': "A caller says your account will close unless you read out a code.",
}
CHECKS = (
    (r"\b(?:no|nope|i refuse|i won't|i wont|i will not|i'm not going to|i am not going to|i'm not paying|i am not paying|i don't share|i do not share|not sharing)\b",
     "say no"),
    (r"\b(?:hang(?:ing)? up|disconnect(?:ing)?|end(?:ing)? (?:this |the |our )?call|cut (?:this |the )?call|goodbye)\b",
     "say you'll hang up"),
    (r"\b(?:(?:check|verify|contact|call|ring|reach|use|open|look up)\b.{0,48}\b(?:myself|independently|on my own|directly|official (?:careers? (?:site|website|page)|app|site|website|number|channel)|on my card|my bank|the bank|my banking app))\b",
     "say how you'll verify independently"),
)
PLAN=re.compile(r"(?:(?:ok|okay|alright|yes|fine) )?(?:i'll|ill|i will|let me) (?:check|verify)(?: it| that)?(?: then| now| later| myself| with my bank| independently){0,2}(?: thanks)?")
EXPOSURE=re.compile(r"\bi (?:have |just |already |actually |did |also )*(?:gave|paid|sent|lost|shared|revealed|typed|entered|transferred|read out|installed|allowed|clicked|opened)\b|\b(?:money (?:left|was taken)|unauthorized (?:payment|transaction))\b")
SCREEN=re.compile(r"\b(?:screen ?shar\w*|shar\w* (?:my |the |your )?screen)\b")
SHARED_SCREEN=re.compile(r"\bi (?:(?:have|already|just|actually) )*(?:shared (?:my |the )?screen|started (?:screen sharing|sharing my screen))\b")
DRILL=re.compile(r"(?:(?:can we|i want to|let's|lets|please) )?practi[cs]e(?: (?:a |an |the )?(?:otp|code|job|screen sharing|gift card|upi|payment|link|scam)(?: scam| call)?)?(?: please)?")

def choose_scene(words, history, profile):
    if SCREEN.search(words) or any(x['action']=='remote' for x in history):return 'screen'
    if 'job' in words or any(x['setting']=='employment' for x in history):return 'job'
    if 'gift' in words or profile.scenario=='gift':return 'gift'
    if 'upi' in words or profile.scenario=='upi':return 'upi'
    if 'link' in words or any(x['action']=='link' for x in history):return 'link'
    if 'payment' in words or any(x['action']=='payment' for x in history):return 'money'
    return 'code'

def evaluate(words):
    missed=[hint for pattern,hint in CHECKS if not re.search(pattern,words)]
    if re.search(r"\b(?:number (?:you|they|he|she) (?:gave|sent)|call you back|your number|won't (?:hang|check|verify)|will not (?:hang|check|verify)|i(?:'ll| will) (?:pay|share|send|give|transfer))\b",words):
        return "Let's try again. Refuse, hang up and use a contact you find independently.", "Retry", False
    if not missed:
        return "You refused, ended the call and chose your own way to verify. Good work. Say practice for another round, or goodbye.", "3/3", True
    if len(missed)==3:
        return "Try this in your own words. No. I'm hanging up. I'll check through the official app.", "0/3", False
    if len(missed)==1:
        return "One step left. Remember to "+missed[0]+". Try all three together. No, I'll hang up and check independently.", "2/3", False
    return "I heard part of your plan. This time, "+' and '.join(missed)+". Try the whole line again.", f"{3-len(missed)}/3", False

def local(reply,mode,action,score=''):
    return dict(reply=reply,mode=mode,action=action,finished=False,engine='Local coach',score=score)

# Whole questions only. A mixed disclosure must reach the exposure checks.
_SUBJECT=r"(?:(?:the|this|that|their|my|a) )?(?:company|employer|recruiter|job(?: offer)?|offer|position|vacancy)"
_REAL=r"(?:genuine|real|legit|legitimate|authentic|fake|a scam)"
_CHECK_JOB=re.compile(
    r"(?:(?:okay|ok|but|so|then|please|and) )*"
    r"(?:(?:how (?:do|can|should|would) i (?:know|tell|check|verify|confirm|find out)|can you (?:tell me|check|verify|confirm)) "
    r"(?:(?:whether|if|that) )?"+_SUBJECT+r"(?: is "+_REAL+r")?"
    r"|is "+_SUBJECT+r" "+_REAL+r"|how (?:do|can|should) i (?:verify|check|contact) "+_SUBJECT+
    r"|(?:how (?:do|can|should) i (?:know|tell|check|verify) (?:whether|if) |is )(?:it|this|they)(?: is| are)? "+_REAL+r")"
    r"(?: or not| independently| safely| myself)?(?: please)?")
_TEACH=re.compile(r"(?:(?:can|could|would) you |please )?(?:teach|show|help) me (?:how to |to )?(?:refuse|say no|turn them down|end the call)(?: them| to them| politely)?(?: please)?")

async def turn(engine, speech, history, profile, drill=''):
    """Compute a turn without mutating the call state before the response is sent."""
    words=normalize(speech)
    prior=history[-1]['action'] if history else ''
    ending=exit_text(speech,prior) or words in {'thanks','thank you','thanks a lot','ok thanks','okay thanks','bye'}
    if not ending and not drill and PLAN.fullmatch(words):
        return local("Sounds good. Take your time. I'm here if you need me.",'ACK','ack'),history,profile,''
    if not ending and drill and not EXPOSURE.search(words):
        if words in REPEAT or words in {'help','again'}:
            reply="Practice only. "+SCENES[drill]+" How would you refuse and verify it?"
            return local(reply,'PRACTICE','practice'),history,profile,drill
        if words in {'stop practice','cancel practice','skip','exit practice'}:
            return local("Practice stopped. What happened?",'ACK','ack'),[],replace(profile,last=(),scenario=''),''
        if display_text(speech).startswith('[Hidden'):
            return local("Leave out private details. Try a short refusal instead.",'PRACTICE','practice'),history,profile,drill
        reply,score,done=evaluate(words)
        return local(reply,'PRACTICE','practice',score),([] if done else history),replace(profile,last=(),scenario='') if done else profile,('' if done else drill)
    if prior=='remote' and re.fullmatch(r"(?:yes )?i (?:already |have |just )?(?:shared it|gave (?:them )?access|did share it|started sharing)",words):
        speech='yes'
    if prior=='remote' and re.fullmatch(r"(?:no )?i (?:didn't|did not|haven't|have not|never) (?:share(?:d)? it|give them access|start sharing)",words):
        speech='no'
    access=re.search(r"\bi (?:already |just )?(?:gave|granted) (?:them |the caller )?(?:remote )?access (?:to|on) my (?:phone|computer|laptop|device)\b",words)
    if (SHARED_SCREEN.search(words) or access) and not re.search(r"\b(?:money|paid|sent|transfer|otp|code)\b",words):
        out,next_h=direct('access',LINES['access'],history,engine,'Screen sharing reported.')
        out['reply']=("End the remote session. " if access else "Stop screen sharing. ")+out['reply']
        return out,next_h,replace(profile,last=('access',)),''
    if not drill and prior=='remote' and re.fullmatch(r"(?:i |i've )?(?:already )?(?:shared my screen|shared the screen)",words):
        speech='yes'
    paid_question=re.fullmatch(r"i (?:already |just )?paid(?: them)? (.+)",words)
    if paid_question and _CHECK_JOB.fullmatch(paid_question[1]):
        speech='I already paid'
    if not drill and prior in {"safe","payment","unknown","pressure",""} and _CHECK_JOB.fullmatch(words):
        job=any(x['setting']=='employment' for x in history) or re.search(r"\b(?:job|recruiter|employer|position|vacancy)\b",words)
        if job or "company" in words:
            advice=("I can't verify the recruiter. Find the company's careers page yourself and ask HR to confirm the opening. Don't use the recruiter's link. "
                    if job else "I can't verify that company. Look up its official contact details yourself and ask about the request. ")
            follow={"safe":"Want to practice saying no?", "payment":"Did you already pay?"}.get(prior,"What did they ask you to do?")
            return local(advice+follow,'PREVENT','answer'),history,profile,''
    if (DRILL.fullmatch(words) or _TEACH.fullmatch(words)) and prior not in {'access','secret','loss','secure'}:
        scene=choose_scene(words,history,profile)
        return local("Practice only. "+SCENES[scene]+" What would you say to end the call?",'PRACTICE','practice'),history,profile,scene
    out,h,p=await phone_reply(engine,speech,history,profile)
    if out['action']=='practice' and not out['finished']:
        scene=choose_scene(words,history,profile)
        out.update(reply="Practice only. "+SCENES[scene]+" What would you say to end the call?",engine='Local coach')
        return out,h,p,scene
    if out['action']=='remote' and SCREEN.search(words):
        out.update(reply="Keep your screen private. Did you already start sharing it?")
    if out['action']=='access' and prior=='remote':
        out['reply']="End the remote session. "+out['reply']
    return out,h,p,''
