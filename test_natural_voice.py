import asyncio
import unittest
from unittest.mock import patch
from natural_voice import Voice,validated,filtered
from regional import Profile
import phone
from fastapi.testclient import TestClient
from dashboard import Feed
from twilio.request_validator import RequestValidator
import test_phone

def sample(s):
    return dict(topic='general',speech=s)

class Natural(unittest.IsolatedAsyncioTestCase):
    async def test_job(self):
        v,h,p,d=Voice('dummy'),[],Profile(),''
        case=[
            ("I recently applied for a remote position and someone contacted me saying I've been selected without an interview.",
             "Skipping the interview makes that offer worth checking."),
            ("They are asking me to transfer a small refundable amount before they release my appointment letter.",
             "Calling a fee refundable doesn't mean you'll get it back."),
            ("I haven't paid anything yet.","Pausing gives you time to check the offer."),
            ("They say I have 10 minutes or I lose the opportunity.","That deadline is designed to stop you checking the offer."),
            ("How do I know whether this company is genuine or not?",
             "Find the official careers page independently and ask HR to confirm the vacancy.")]
        with patch('natural_voice.generate',side_effect=[sample(x[1]) for x in case]) as req:
            for t,s in case:
                o,h,p,d=await v.answer(t,h,p,d)
                self.assertIn(s,o['reply'])
                self.assertIn('Groq generated',o['engine'])
                v.commit(o)
            data=req.await_args.args[1]
            self.assertEqual(len(data['previous']),4)
            self.assertIn('refundable',data['previous'][1]['caller'])
            self.assertNotIn('10',str(data))
            self.assertIn("recruiter's link",o['reply'])
            o,h,p,d=await v.answer('Can you teach me how to refuse them?',h,p,d)
            self.assertEqual(d,'job')
            self.assertEqual(req.await_count,5)

    async def test_recovery(self):
        v,h,p,d=Voice('dummy'),[],Profile(),''
        with patch('natural_voice.generate',return_value=sample('The caller may be trying to access your account.')) as req:
            for t in ["They asked me for my OTP.","Yes. I shared it.","I think","think money was deducted.","Actually, I'm in India. What to do?","I'm in India. Which number to call?"]:
                o,h,p,d=await v.answer(t,h,p,d)
                v.commit(o)
            self.assertIn('one nine three zero',o['reply'])
            self.assertEqual(o['mode'],'RECOVER')
            self.assertEqual(v.recent,[])
            req.assert_awaited_once()

    async def test_reject(self):
        for s in ['Please share your secret code.', 'Call this number 123.', 'The recruiter is genuine.',
                  'Use their link to apply.', 'Please send the money now.', 'I verified the company.',
                  'You already paid. Click yes.', 'Please call them back.','You should pay the recruiter.']:
            self.assertFalse(validated(s,[]),s)
        for t in ['my code is five six seven eight','my password is abc','a@b.com','my name is Test','my PIN is 1234']:
            self.assertFalse(filtered(t))
        with patch('natural_voice.generate') as gen:
            v=Voice('dummy')
            o,*_=await v.answer('My OTP is 1234',[],Profile())
            v.commit(o)
            gen.assert_not_called()
            self.assertFalse(v.recent)

    async def test_timeout_and_repeat(self):
        v=Voice('dummy')
        with patch('natural_voice.generate',side_effect=[TimeoutError(),sample('Click the link now.')]):
            for i in range(2):
                o,*_=await v.answer('They asked me for my OTP',[],Profile())
                self.assertIn('Local fallback',o['engine'])
                self.assertIn('code',o['reply'])
        self.assertEqual(v.remaining,6)
        self.assertFalse(validated('A deadline creates extra pressure.',[dict(coach='A deadline creates extra pressure.')]))

    async def test_interruption(self):
        v=Voice('dummy')
        with patch('natural_voice.generate',side_effect=asyncio.CancelledError):
            with self.assertRaises(asyncio.CancelledError):
                await v.answer('They asked for money',[],Profile())
        self.assertEqual(v.recent,[])

class Wire(unittest.TestCase):
    setup_call=test_phone.Phone.setup_call
    connect=test_phone.Phone.connect
    prompt=test_phone.Phone.prompt
    def test_signed_voice_generation(self):
        self.feed=Feed()
        self.c=TestClient(phone.build("example.org","mock","dummy",feed=self.feed))
        self.sign=RequestValidator("mock").compute_signature
        line="An unexpected request like that deserves a pause."
        with patch('natural_voice.generate',return_value=sample(line)) as gen,self.connect() as ws:
            ws.send_json(dict(type='setup',callSid='CAexample'))
            reply=self.prompt(ws,'They asked me for my OTP.')
            self.assertIn(line,reply['token'])
            self.assertIn('code',reply['token'])
            self.assertIn('bank',self.prompt(ws,'yes')['token'])
            self.assertEqual(self.prompt(ws,'goodbye')['type'],'end')
            gen.assert_awaited_once()
