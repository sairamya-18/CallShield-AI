"""Offline tests of the optional phone adapter, using dummy signed fixtures."""
import unittest
import asyncio, threading
from unittest.mock import patch
from dashboard import Feed
from dialogue import turn
from xml.etree import ElementTree as XML
from urllib.parse import urlparse
from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
try:
    from twilio.request_validator import RequestValidator
except ImportError:
    RequestValidator=None

@unittest.skipUnless(RequestValidator,"Install requirements.txt to include phone tests")
class Phone(unittest.TestCase):
    def setUp(self):
        import phone
        self.feed=Feed()
        self.c=TestClient(phone.build("example.org","mock",feed=self.feed))
        self.sign=RequestValidator("mock").compute_signature

    def setup_call(self):
        form={"CallSid":"CAexample"}
        r=self.c.post("/voice",data=form,headers={"X-Twilio-Signature":self.sign("https://example.org/voice",form)})
        self.assertEqual(r.status_code,200)
        relay=XML.fromstring(r.content).find("./Connect/ConversationRelay")
        self.assertEqual({x.get("code") for x in relay.findall("Language")},{"en-IN","en-US"})
        url=relay.get("url")
        return urlparse(url).path,{"X-Twilio-Signature":self.sign(url,{})}

    def test_signatures(self):
        self.assertEqual(self.c.post("/voice",data={"CallSid":"xx"}).status_code,403)
        path,h=self.setup_call()
        with self.assertRaises(WebSocketDisconnect):
            with self.c.websocket_connect(path): pass
        with self.c.websocket_connect(path,headers=h) as ws:
            ws.send_json(dict(type="setup", callSid="wrong"))
            self.assertEqual(ws.receive()["type"],"websocket.close")
        with self.assertRaises(WebSocketDisconnect):
            with self.c.websocket_connect(path,headers=h): pass

    def test_call(self):
        path,h=self.setup_call()
        with self.c.websocket_connect(path,headers=h) as ws:
            ws.send_json(dict(type="setup",callSid="CAexample"))
            ws.send_json(dict(type="prompt",last=False,voicePrompt="I already paid"))
            def say(text):
                ws.send_json(dict(type="prompt",last=True,voicePrompt=text))
                return ws.receive_json()
            self.assertIn("India",say("India")["token"])
            self.assertIn("PIN",say("They want my UPI PIN to receive money")["token"])
            ws.send_json(dict(type="interrupt"))
            self.assertEqual(say("Switch to American English")["ttsLanguage"],"en-US")
            self.assertEqual(ws.receive_json()["lang"],"en-US")
            self.assertIn("bank",say("yes")["token"])
            self.assertIn("one nine three zero",say("yes")["token"])
            self.assertEqual(say("thanks")["type"],"end")

    def connect(self):
        path,h=self.setup_call()
        return self.c.websocket_connect(path,headers=h)

    def prompt(self,ws,text):
        ws.send_json(dict(type='prompt',last=True,voicePrompt=text))
        return ws.receive_json()

    def test_recover_end_and_retry(self):
        for bye in ['No, thank you.', 'ok bye']:
            with self.connect() as ws:
                ws.send_json(dict(type='setup',callSid='CAexample'))
                for speech in ['One call me from my bank.', 'significance cream',
                               'Asked me to share the screen.', 'Yes.', 'No.']:
                    self.assertEqual(self.prompt(ws,speech)['type'],'text')
                self.assertEqual(self.prompt(ws,bye)['type'],'end')
                self.assertEqual(ws.receive()['type'],'websocket.close')
                rows=self.feed.snapshot()['events']
                self.assertEqual([r['mode'] for r in rows],
                                 ['OPEN','CLARIFY','CLARIFY','PREVENT','RECOVER','RECOVER','END'])
                self.assertEqual(rows[-1]['heard'],bye)
                self.assertFalse(rows[-1]['choice'])
        form={'CallSid':'third'}
        r=self.c.post('/voice',data=form,headers={'X-Twilio-Signature':self.sign('https://example.org/voice',form)})
        self.assertIn('Reject',r.text)

    def test_keypad_coaching(self):
        with self.connect() as ws:
            ws.send_json(dict(type='setup',callSid='CAexample'))
            ws.send_json(dict(type='dtmf',digit='1'))  # no question yet
            self.assertIn('screen',self.prompt(ws,'They asked me to share my screen')['token'])
            ws.send_json(dict(type='dtmf',digit='2'))
            self.assertIn('practice',ws.receive_json()['token'])
            self.assertIn('screen',self.prompt(ws,'yes')['token'])
            self.prompt(ws,'No.')
            self.prompt(ws,"No. I'll hang up and check the official app.")
            self.assertEqual(self.prompt(ws,'bye')['type'],'end')
            self.assertEqual(ws.receive()['type'],'websocket.close')
        rows=self.feed.snapshot()['events']
        self.assertEqual(rows[2]['source'],'Keypad')
        self.assertIn('1/3',rows[4]['info'])
        self.assertIn('3/3',rows[5]['info'])

    def test_interrupt_pending(self):
        started=threading.Event()
        cancelled=threading.Event()
        async def slow(engine,text,*args):
            if text=='please wait':
                started.set()
                try:
                    await asyncio.sleep(12)
                finally:
                    cancelled.set()
            return await turn(engine,text,*args)
        with patch('phone.turn',slow),self.connect() as ws:
            ws.send_json(dict(type='setup',callSid='CAexample'))
            ws.send_json(dict(type='prompt',last=True,voicePrompt='please wait'))
            self.assertTrue(started.wait(2))
            ws.send_json(dict(type='interrupt'))
            self.assertIn('code',self.prompt(ws,'They asked for my OTP')['token'])
            self.assertTrue(cancelled.is_set())
            self.assertEqual(self.prompt(ws,'ok bye')['type'],'end')
            self.assertEqual(ws.receive()['type'],'websocket.close')
        self.assertEqual(self.feed.snapshot()['empty'],1)
        self.assertEqual(self.feed.snapshot()['turns'],2)

    def test_mask_and_dashboard_isolation(self):
        self.assertEqual(self.c.get('/events').status_code,404)
        self.assertEqual(self.c.get('/').status_code,404)
        with self.connect() as ws:
            ws.send_json(dict(type='setup',callSid='CAexample'))
            self.prompt(ws,'My code is 123456')
            self.assertEqual(self.prompt(ws,'bye')['type'],'end')
            self.assertEqual(ws.receive()['type'],'websocket.close')
        self.assertNotIn('123456',str(self.feed.snapshot()))

    def test_twiml(self):
        import phone
        for lang in ('en-IN','en-US'):
            root=XML.fromstring(phone.twiml('example.org','example',lang))
            relay=root.find('./Connect/ConversationRelay')
            self.assertEqual(relay.get('language'),lang)
            self.assertEqual(relay.get('transcriptionProvider'),'Deepgram')
            self.assertEqual(relay.get('ttsProvider'),'ElevenLabs')
            self.assertEqual(relay.get('turnDetection'),'true')
            self.assertEqual(relay.get('dtmfDetection'),'true')
            self.assertEqual(relay.get('interruptible'),'any')
            self.assertEqual(relay.get('ignoreBackchannel'),'false')
            self.assertEqual(root.find('./Say').text,phone.CLOSE)
