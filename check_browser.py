"""Offline checks for the browser add-on. Never contacts Twilio."""
import re, time
import unittest
import jwt
import httpx
from fastapi.testclient import TestClient
from browser_call import BrowserSession, Feed, local_app, temporary_app, build

AC='AC'+'a'*32
SK='SK'+'b'*32
SECRET='dummy-key-used-by-offline-tests-only'
AP='AP'+'c'*32
ADDR='127.0.0.1:43210'
ORIGIN='http://'+ADDR

class PanelTests(unittest.TestCase):
    def open(self,live):
        self.session=BrowserSession(Feed(),credentials=(AC,SK,SECRET,AP) if live else None)
        self.client=TestClient(local_app(ADDR,self.session),base_url=ORIGIN)
        page=self.client.get('/')
        self.assertEqual(page.status_code,200)
        self.assertNotIn(SECRET,page.text)
        self.assertIn("frame-ancestors 'none'",page.headers['content-security-policy'])
        nonce=re.search(r'nonce="([^"]+)"',page.text)[1]
        self.headers={'Origin':ORIGIN,'X-CallShield':nonce}

    def test_offline(self):
        self.open(False)
        self.assertFalse(self.client.get('/events').json()['live'])
        self.assertEqual(self.client.post('/token',headers=self.headers).status_code,403)
        self.assertIn('Twilio.Device',self.client.get('/sdk.js').text)

    def test_network_boundary(self):
        self.open(True)
        self.assertEqual(self.client.post('/token').status_code,403)
        self.assertEqual(self.client.post('/token',headers={**self.headers,'Origin':'https://example.org'}).status_code,403)
        self.assertEqual(self.client.get('/events',headers={'Host':'example.org'}).status_code,403)
        self.assertEqual(self.client.get('/',headers={'Sec-Fetch-Site':'cross-site'}).status_code,403)
        self.assertEqual(self.session.remaining,2)
        public=TestClient(build('example.org','testing'))
        self.assertEqual(public.post('/token',headers=self.headers).status_code,404)
        self.assertEqual(public.get('/events').status_code,404)
        self.assertEqual(public.get('/').status_code,404)

    def test_outgoing_only(self):
        self.open(True)
        for i in range(2):
            result=self.client.post('/token',headers=self.headers)
            self.assertEqual(result.headers['cache-control'],'no-store')
            claims=jwt.decode(result.json()['token'],SECRET,algorithms=['HS256'])
            self.assertEqual(claims['grants']['voice'],{'outgoing':{'application_sid':AP}})
            self.assertEqual(claims['iss'],SK)
            self.assertEqual(claims['sub'],AC)
            self.assertLessEqual(claims["exp"]-int(time.time()),300)
        self.assertEqual(self.client.post('/token',headers=self.headers).status_code,403)

    def test_expired(self):
        self.open(True)
        self.session.end=0
        self.assertEqual(self.client.post('/token',headers=self.headers).status_code,403)

class AppTests(unittest.IsolatedAsyncioTestCase):
    async def test_cleanup_on_exception(self):
        calls=[]
        def mock(req):
            calls.append(req.method)
            if req.method=='POST':
                self.assertTrue(req.url.path.endswith('/Applications.json'))
                self.assertIn(b'VoiceMethod=POST',req.content)
                self.assertIn(b'example.org%2Fvoice',req.content)
                return httpx.Response(201,json={'sid':AP})
            self.assertTrue(req.url.path.endswith('/Applications/'+AP+'.json'))
            return httpx.Response(204)
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
            with self.assertRaises(RuntimeError):
                async with temporary_app(client,AC,'example.org') as app:
                    self.assertEqual(app,AP)
                    raise RuntimeError('simulated server stop')
        self.assertEqual(calls,['POST','DELETE'])

    async def test_creation_fails(self):
        def mock(req):
            self.assertEqual(req.method,'POST')
            return httpx.Response(401)
        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
            with self.assertRaises(SystemExit):
                async with temporary_app(client,AC,'example.org'):
                    self.fail('Dashboard should stay closed if setup fails.')

if __name__=='__main__':unittest.main()
