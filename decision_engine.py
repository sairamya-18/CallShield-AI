"""Practice-only policy. Keeps one previous question per caller, without storing text."""
import re
from classifier import normalize
from detector import analyze, scripts

MODES = ['PREVENT', 'RECOVER', 'PRACTICE', 'CLARIFY']
MODE = {**dict.fromkeys(['code','payment','received','remote','link','pressure','safe'],'PREVENT'),
        **dict.fromkeys(['secret','access','secure','loss'],'RECOVER'),
        **dict.fromkeys(['practice','done'],'PRACTICE'),
        'unknown':'CLARIFY'}
EXPOSURE = {'secret','access','secure'}
PROMPTS = dict(scripts)
PROMPTS['unknown'] = ('I need a little more context. What, if anything, were you asked to do? '
                      'Please leave out private details.')
PROMPTS['pressure'] = 'Pause and verify independently. What exactly did they ask you to do?'

def decide(text, prior='unknown'):
    prior = prior if prior in MODE else 'unknown'
    s = normalize(text)
    base = analyze(text,prior)
    action,reason = base['label'], base['reason']
    def result(label,why):
        return dict(mode=MODE.get(label),action=label,reason=why,reply=PROMPTS[label],
                    finished=label=='end',topic=base['model_topic'])
    def has(regex):
        return bool(re.search(r'\b(?:'+regex+r')\b',s))
    if action=='end':
        return result('end','Close session')
    if has('repeat|say that again') and prior!='unknown':
        return result(prior,'Repeat the previous guidance')
    if prior=='practice' and has("hang up|call .* myself|check .* myself|won't share|will not share"):
        return result('done','Refusal rehearsed')
    # Actual first-person reports take precedence over practice requests.
    hypothetical = has(r'what if|if i|suppose|imagine|pretend|hypothetically|they said i|they claim i')
    negative = has(r"never|nearly|almost|not|didn't|haven't|didnt|havent|no money")
    mundane = has(r'usual|groceries|shopping|regular|train ticket|restaurant')
    if not (hypothetical or negative or mundane):
        if has(r"(?:i|we) (?:just |already |have )*(?:paid (?:them|him|her|the recruiter|the stranger|the caller|the broker)|transferred money|sent money|wired money)"):
            return result('loss','First-person payment report')
        if prior in ('code','received') and has(r'i (?:told|gave|read|sent|shared) .*(?:digits|it|code|otp)'):
            return result('secret','Disclosure follows a question about a code')
        if has(r'i let .+ (?:control|operate|access) my (?:laptop|device|computer|phone)'):
            return result('access','Device access reported')
    if action in EXPOSURE or action=='loss':
        if prior in EXPOSURE and action=='secure':
            return result(action,reason)
        if (not hypothetical and not has('nearly|almost')) or reason=='Answer to the last question':
            return result(action,reason)
        return result('unknown','Check whether the event actually happened')
    if prior in EXPOSURE and action=='safe' and has("didn't pay|not pay|haven't paid|no money"):
        return result('secure','No payment does not resolve a prior exposure')
    if has(r'practice|practise|rehearse|role ?play|simulate|teach me|learn how') or (prior=='safe' and has('yes|sure|please')):
        return result('practice','Caller requests a rehearsal')
    if prior in EXPOSURE and has('no money|i never paid|nothing left my account'):
        return result('secure','Previously reported exposure')
    if action in ('practice','done','safe'):
        return result(action,reason)
    if has('nearly|almost') and has('paid|transferred|shared'):
        return result('safe','Caller describes stopping before the action')
    if has('delivered successfully|package was delivered|was delivered|order arrived|photos of') and not has('pay|code|link|otp|fee|url|pin|password'):
        return result('unknown','Routine update with no specific request')
    if has('blocked|suspended') and not has('unless|demand|immediately|pay|click|link|code|otp|threat'):
        return result('unknown','Unverified warning without a concrete request')
    if action=='unknown' and has('threatened|threatening|under arrest'):
        return result('pressure','Pressure reported')
    return result(action,reason)

def conversation(*turns):
    prior='unknown'
    for text in turns:
        out=decide(text,prior)
        yield {'caller':text,**out}
        if out['finished']:
            break
        prior=out['action']

if __name__=='__main__':
    print('CallShield | fictional practice only | type stop to exit')
    prior='unknown'
    while True:
        try:
            turn=input('You > ')
        except (EOFError,KeyboardInterrupt):
            break
        step=decide(turn,prior)
        print(step['mode'] or 'END','>',step['reply'])
        if step['finished']:
            break
        prior=step['action']
