import unittest
from unittest.mock import patch
from context import Engine, MODEL
from dialogue import turn, Profile
from phone import source_label
from relay_ngrok import check_groq_key

class ModelTests(unittest.IsolatedAsyncioTestCase):
    async def test_replay(self):
        e,h,p,d=Engine(),[],Profile(),''
        for i,t in enumerate(["They asked me for my OTP.","Yes. I shared it.","I think",
            "think money was deducted.","Actually, I'm in India. What to do?",
            "I'm in India. Which number to call?","Which number should I call?","No. Thank you. Bye."]):
            o,h,p,d=await turn(e,t,h,p,d)
            if i in (4,5,6):
                self.assertEqual((p.region,o['mode'],h[-1]['action']),('IN','RECOVER','loss'))
                self.assertIn('one nine three zero',o['reply'])
        self.assertTrue(o['finished'])

    async def test_unknown_country(self):
        h=[dict(action='loss',setting='bank')]
        o,h,p,d=await turn(Engine(),"Which number to call?",h,Profile())
        self.assertIn('country',o['reply'])
        o,h,p,d=await turn(Engine(),"India",h,p)
        self.assertIn('one nine three zero',o['reply'])

    async def test_hosted(self):
        with patch('context.groq',return_value=dict(route='code',setting='bank',tone='neutral')) as request:
            e=Engine('dummy')
            o,h,p,d=await turn(e,"They asked me for my OTP.",[],Profile())
            self.assertIn(MODEL,source_label(o))
            self.assertEqual(h[-1]['setting'],'bank')
            o,h,p,d=await turn(e,"Yes. I shared it.",h,p)
            self.assertEqual(o['mode'],'RECOVER')
            request.assert_awaited_once()

    async def test_timeout(self):
        with patch('context.groq',side_effect=TimeoutError):
            o,*_=await turn(Engine('dummy'),"They asked me for my OTP.",[],Profile())
            self.assertIn('unavailable',source_label(o))
            self.assertEqual(o['action'],'code')

    async def test_check_failure(self):
        with patch('natural_voice.generate',side_effect=ValueError):
            with self.assertRaises(SystemExit):
                await check_groq_key('dummy')
