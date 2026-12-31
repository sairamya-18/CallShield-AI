"""Loopback dashboard for CallShield. Preview by default, browser Voice SDK with --live."""
import argparse
import asyncio
import contextlib
import getpass
import os
from pathlib import Path
import re
import secrets
import socket
import subprocess
import sys
import time
import webbrowser

HERE=Path(__file__).resolve().parent
for candidate in (HERE, HERE.parent, HERE.parent/'CallShield-Relay'):
    if all((candidate/f).is_file() for f in ('start.py','phone.py','dashboard.py','model.json')):
        sys.path.insert(0,str(candidate))
        break
else:
    raise SystemExit("Extract the browser add-on beside start.py inside CallShield-Relay.")

import httpx
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from twilio.jwt.access_token import AccessToken
from twilio.jwt.access_token.grants import VoiceGrant
from dashboard import Feed
from phone import build, MAX_CALLS, MAX_SECONDS
from start import TestServer, find_tunnel, TTL

POLICY=("default-src 'none'; script-src 'self' 'nonce-{nonce}'; style-src 'unsafe-inline'; "
        "connect-src 'self' wss://voice-js.roaming.twilio.com https://eventgw.twilio.com "
        "https://media.twiliocdn.com https://sdk.twilio.com; "
        "media-src 'self' blob: mediastream: https://media.twiliocdn.com https://sdk.twilio.com; "
        "worker-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")

class BrowserSession:
    def __init__(self,feed,locale='en-IN',credentials=None):
        self.feed=feed
        self.locale=locale
        self.credentials=credentials
        self.remaining=MAX_CALLS if credentials else 0
        self.end=time.monotonic()+TTL

    def seconds(self):
        return max(0,int(self.end-time.monotonic()))

    def issue(self):
        if not self.credentials or self.remaining<=0 or self.seconds()<30:
            raise HTTPException(403,'No test attempts available.')
        account,key,secret,application=self.credentials
        grant=VoiceGrant(outgoing_application_sid=application)
        token=AccessToken(account,key,secret,identity='coach_'+secrets.token_hex(8),
                          ttl=min(self.seconds(),MAX_SECONDS+60),grants=[grant]).to_jwt()
        self.remaining-=1
        return token.decode() if isinstance(token,bytes) else token

def local_app(address,session):
    """Local-only API. No account credentials cross into the page."""
    api=FastAPI(openapi_url=None,docs_url=None,redoc_url=None)
    nonce=secrets.token_urlsafe(24)
    page=(HERE/'browser_panel.html').read_text(encoding='utf-8').replace('NONCE_VALUE',nonce)
    sdk=(HERE/'twilio.min.js').read_bytes()
    @api.middleware('http')
    async def restrict(request:Request,call_next):
        h=request.headers
        if (h.get('host')!=address or h.get('sec-fetch-site','none') not in ('none','same-origin')
            or h.get('origin','http://'+address)!='http://'+address):
            return Response(status_code=403)
        res=await call_next(request)
        res.headers.update({'Cache-Control':'no-store','Referrer-Policy':'no-referrer',
                            'Content-Security-Policy':POLICY.format(nonce=nonce),
                            'X-Content-Type-Options':'nosniff','Permissions-Policy':'microphone=(self), camera=()'})
        return res

    @api.get('/')
    async def home():
        return Response(page,media_type='text/html')

    @api.get('/sdk.js')
    async def script():
        return Response(sdk,media_type='application/javascript')

    @api.get('/events')
    async def updates():
        return dict(**session.feed.snapshot(),live=bool(session.credentials),locale=session.locale,
                    remaining=session.remaining,seconds=session.seconds(),limit=MAX_SECONDS)

    @api.post('/token')
    async def issue(req:Request):
        if req.headers.get('origin')!='http://'+address or req.headers.get('x-callshield')!=nonce:
            raise HTTPException(403)
        return {'token':session.issue()}
    return api

@contextlib.contextmanager
def reserve():
    with socket.socket(socket.AF_INET,socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1',0))
        sock.listen(32)
        sock.setblocking(False)
        yield sock

@contextlib.asynccontextmanager
async def serving(app,sock):
    server=TestServer(uvicorn.Config(app,access_log=False,log_level='warning',ws='auto',
                     ws_max_size=32768,timeout_graceful_shutdown=2,lifespan='off',proxy_headers=False,
                     limit_concurrency=18))
    task=asyncio.create_task(server.serve(sockets=[sock]))
    try:
        while not server.started:
            if task.done():
                await task
                raise SystemExit('Local server could not start.')
            await asyncio.sleep(.05)
        yield
    finally:
        server.should_exit=True
        await task

@contextlib.asynccontextmanager
async def quick_tunnel(exe,port):
    proc=await asyncio.create_subprocess_exec(exe,'tunnel','--url','http://127.0.0.1:'+str(port),
        stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('TWILIO_','GROQ_'))})
    async def address():
        while line:=await proc.stdout.readline():
            url=re.search(rb'https://([a-z0-9-]+\.trycloudflare\.com)\b',line)
            if url:return url.group(1).decode()
        raise SystemExit('Tunnel stopped. Check cloudflared configuration and internet access.')
    async def drain():
        while await proc.stdout.read(4096):pass
    reader=None
    try:
        try:
            host=await asyncio.wait_for(address(),45)
        except asyncio.TimeoutError:
            raise SystemExit('Tunnel timed out. Check cloudflared and your connection.')
        reader=asyncio.create_task(drain())
        yield host,proc
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):proc.terminate()
            try:await asyncio.wait_for(proc.wait(),4)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
        if reader:
            reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):await reader

@contextlib.asynccontextmanager
async def temporary_app(client,account,host):
    # Only remove the newly created application. Never modify a number or another app.
    base='https://api.twilio.com/2010-04-01/Accounts/'+account+'/Applications'
    name='CallShield browser '+secrets.token_hex(4)
    print('Temporary TwiML App name:',name,flush=True)
    try:
        r=await client.post(base+'.json',data={'FriendlyName':name,'VoiceMethod':'POST','VoiceUrl':'https://'+host+'/voice'})
        if r.status_code!=201:
            raise SystemExit('Twilio did not create the app (HTTP '+str(r.status_code)+'). Check the Account SID and Standard API key pair.')
        sid=r.json().get('sid','')
        if not re.fullmatch('AP[0-9a-fA-F]{32}',sid):
            raise ValueError()
    except (httpx.HTTPError,ValueError,TypeError,AttributeError):
        raise SystemExit('Could not confirm app creation. Check TwiML Apps for the temporary name above before retrying.')
    try:
        yield sid
    finally:
        removed=False
        try:
            delete=await client.delete(base+'/'+sid+'.json')
            removed=delete.status_code==204
        except httpx.HTTPError:
            pass
        print('Temporary TwiML App removed.' if removed else 'Check TwiML Apps and remove only the temporary app named '+name+' if still present.')

async def show(session,proc=None,launch=True):
    with reserve() as sock:
        address='127.0.0.1:'+str(sock.getsockname()[1])
        async with serving(local_app(address,session),sock):
            url='http://'+address+'/'
            print('Open your dashboard in Chrome or Edge:',url,flush=True)
            print('Keep PowerShell open. Press Ctrl+C here to exit.',flush=True)
            if launch:
                with contextlib.suppress(webbrowser.Error,OSError):
                    await asyncio.to_thread(webbrowser.open,url)
            while not proc or (proc.returncode is None and session.seconds()>0):
                await asyncio.sleep(.5)
            print('Live window closed. To run another test, restart the script.')

async def live(exe,locale,account,auth,key,secret,launch=True):
    feed=Feed()
    with reserve() as sock:
        print('Starting temporary tunnel for the signed Twilio endpoints only.')
        async with quick_tunnel(exe,sock.getsockname()[1]) as (host,proc):
            async with serving(build(host,auth,'',locale,feed),sock):
                async with httpx.AsyncClient(auth=(key,secret),trust_env=False,timeout=12) as client:
                    async with temporary_app(client,account,host) as sid:
                        await show(BrowserSession(feed,locale,(account,key,secret,sid)),proc,launch)

def read_field(name,prefix=''):
    value=getpass.getpass(name+' (hidden): ').strip()
    if not value or (prefix and not re.fullmatch(prefix+'[0-9a-fA-F]{32}',value)):
        raise SystemExit('Check the '+name+' and run again.')
    return value

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true')
    parser.add_argument('--us',action='store_true')
    parser.add_argument('--cloudflared',default=find_tunnel())
    parser.add_argument('--no-open',action='store_true')
    args=parser.parse_args()
    locale='en-US' if args.us else 'en-IN'
    if not args.live:
        print('FREE PREVIEW | Microphone check only. No cloud connection or call.')
        asyncio.run(show(BrowserSession(Feed(),locale),launch=not args.no_open))
        return
    if not args.cloudflared:
        raise SystemExit('Use --cloudflared "C:\\path\\to\\cloudflared.exe" with your trusted cloudflared binary.')
    if not sys.stdin.isatty():raise SystemExit('Use an interactive PowerShell window for hidden credentials.')
    print('Live browser test. A temporary TwiML App will be created in your account and removed on normal exit.')
    print('No number purchase. Clicking Call CallShield uses Twilio credit. Two attempts per run, up to four minutes each.')
    if input('Type CREATE to allow this temporary TwiML App, or Enter to cancel: ').strip()!='CREATE':
        return
    print('Use the same upgraded Twilio account for all four fields. Paste into this terminal only.')
    ac=read_field('Account SID starting AC','AC')
    auth=read_field('Account Auth Token')
    key=read_field('Standard API Key SID starting SK','SK')
    secret=read_field('API Key Secret')
    asyncio.run(live(args.cloudflared,locale,ac,auth,key,secret,not args.no_open))

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('Stopped.')
    except FileNotFoundError:raise SystemExit('Check the path to cloudflared and extract all browser add-on files.')
