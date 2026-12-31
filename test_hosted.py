"""Exercise the telephone deployment with synthetic signed events and no account."""
import os
import unittest
import xml.etree.ElementTree as ET
from urllib.parse import urlparse
from unittest.mock import patch
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator
from hosted import create_app

DOMAIN='coach.example.org'
VOICE='https://'+DOMAIN+'/voice'
DUMMY='+12025550100'
SETTINGS={'RENDER_EXTERNAL_HOSTNAME':DOMAIN,'TWILIO_AUTH_TOKEN':'mock-credential','TWILIO_NUMBER':DUMMY}

class HostedTests(unittest.TestCase):
    def setUp(self):
        with patch.dict(os.environ,SETTINGS,clear=True):
            self.server=TestClient(create_app())
        self.sign=RequestValidator('mock-credential').compute_signature

    def post(self,sid='CAdemo',dest=DUMMY,direction='inbound'):
        form={'CallSid':sid,'To':dest,'Direction':direction,'From':'+12025550101'}
        return self.server.post('/voice',data=form,headers={'X-Twilio-Signature':self.sign(VOICE,form)})

    def connect(self,sid='CAdemo'):
        r=self.post(sid)
        node=ET.fromstring(r.content).find('./Connect/ConversationRelay')
        url=node.attrib['url']
        self.assertEqual(urlparse(url).netloc,DOMAIN)
        return self.server.websocket_connect(urlparse(url).path,headers={'X-Twilio-Signature':self.sign(url,{})})

    def say(self,ws,text):
        ws.send_json({'type':'prompt','voicePrompt':text,'last':True})
        return ws.receive_json()

    def test_only_public_health(self):
        self.assertEqual(self.server.get('/healthz').json()['status'],'ok')
        self.assertNotIn(DUMMY,self.server.get('/').text)
        for path in ('/events','/docs','/token','/openapi.json','/browser_panel.html'):
            self.assertEqual(self.server.get(path).status_code,404)
        self.assertEqual(self.server.post('/token').status_code,404)

    def test_fail_closed(self):
        for field in SETTINGS:
            config=SETTINGS.copy()
            del config[field]
            with patch.dict(os.environ,config,clear=True),self.assertRaises(ValueError):
                create_app()
        with patch.dict(os.environ,dict(SETTINGS,PUBLIC_HOST='https://bad.example/voice'),clear=True),self.assertRaises(ValueError):
            create_app()

    def test_destinations(self):
        self.assertEqual(self.post(dest='+12025550199').status_code,403)
        self.assertEqual(self.post(direction='outbound-api').status_code,403)
        self.assertEqual(self.server.post('/voice',data={'CallSid':'mock'}).status_code,403)
        self.assertEqual(self.server.post('/voice',content=b'x'*32001).status_code,413)

    def test_reusable_after_two_calls(self):
        for i in range(5):
            sid='CA'+str(i)
            with self.connect(sid) as ws:
                ws.send_json({'type':'setup','callSid':sid})
                self.assertIn('screen',self.say(ws,'They asked me to share my screen')['token'])
                self.assertIn('practice',self.say(ws,'No')['token'])
                self.assertIn('screen',self.say(ws,'Yes')['token'])
                result=self.say(ws,"No. I'll hang up and call my bank myself.")
                self.assertIn('refused',result['token'])
                self.assertEqual(self.say(ws,'Okay. Goodbye.')['type'],'end')
                self.assertEqual(ws.receive()['type'],'websocket.close')

    def test_separate_simultaneous_call_state(self):
        with self.connect('CA1') as one,self.connect('CA2') as two:
            for sid,ws in [('CA1',one),('CA2',two)]:
                ws.send_json(dict(type='setup',callSid=sid))
            self.assertIn('code',self.say(one,'They asked for my OTP')['token'])
            self.assertIn('screen',self.say(two,'They want me to share my screen')['token'])
            self.assertIn('bank',self.say(one,'yes')['token'])
            self.assertIn('practice',self.say(two,'no')['token'])
            self.assertIn('India',self.say(one,'India')['token'])
            self.assertIn('screen',self.say(two,'yes')['token'])
            for ws in (one,two):
                self.assertEqual(self.say(ws,'goodbye')['type'],'end')

    def test_recovery_script(self):
        with self.connect() as ws:
            ws.send_json(dict(type='setup',callSid='CAdemo'))
            for txt,expected in [('They asked me for my OTP','code'),('Yes','bank'),('Yes','payment'),
                                 ("I'm in India",'one nine three zero')]:
                self.assertIn(expected,self.say(ws,txt)['token'])
            self.assertEqual(self.say(ws,"No, thank you.")['type'],'end')

    def test_northflank_single_port(self):
        config=SETTINGS.copy()
        config['NF_HOSTS']=config.pop('RENDER_EXTERNAL_HOSTNAME')+',alt.example.org'
        with patch.dict(os.environ,config,clear=True):
            self.server=TestClient(create_app())
        self.assertIn('wss://'+DOMAIN+'/relay/',self.post().text)

class HostedGroqTest(unittest.TestCase):
    post=HostedTests.post
    connect=HostedTests.connect
    say=HostedTests.say
    def test_groq_path(self):
        with patch.dict(os.environ,dict(SETTINGS,GROQ_API_KEY='mock-only'),clear=True):
            self.server=TestClient(create_app())
        self.sign=RequestValidator('mock-credential').compute_signature
        self.assertTrue(self.server.get('/healthz').json()['groq_configured'])
        line='That request puts your account at risk.'
        with patch('natural_voice.generate',return_value=dict(topic='code',speech=line)) as model,self.connect() as ws:
            ws.send_json(dict(type='setup',callSid='CAdemo'))
            self.assertIn(line,self.say(ws,'They asked for my OTP.')['token'])
            self.assertIn('bank',self.say(ws,'Yes')['token'])
            self.assertEqual(self.say(ws,'goodbye')['type'],'end')
            model.assert_awaited_once()

class SetupTest(unittest.TestCase):
    def test_explicit_setup_has_no_voice_routes(self):
        with patch.dict(os.environ,dict(RENDER_EXTERNAL_HOSTNAME=DOMAIN,CALLSHIELD_SETUP='1'),clear=True):
            c=TestClient(create_app())
            self.assertFalse(c.get('/healthz').json()['voice_configured'])
            self.assertIn('Phone access pending',c.get('/').text)
            self.assertEqual(c.post('/voice').status_code,404)
            self.assertEqual(c.get('/token').status_code,404)
        with patch.dict(os.environ,dict(SETTINGS,CALLSHIELD_SETUP='1'),clear=True):
            c=TestClient(create_app())
            self.assertTrue(c.get('/healthz').json()['voice_configured'])
            self.assertEqual(c.post('/voice').status_code,403)
