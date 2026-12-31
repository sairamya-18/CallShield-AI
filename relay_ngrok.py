"""CallShield browser launcher with a verified tunnel. No Twilio call during checks."""
import argparse, json, shutil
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
for candidate in (HERE,Path.cwd(),HERE.parent,HERE.parent/'CallShield-Relay'):

    if all((candidate/f).is_file() for f in ('start.py','phone.py','dashboard.py','model.json','browser_panel.html','twilio.min.js')):
        HERE=candidate
        sys.path.insert(0,str(candidate))
        break
else:
    raise SystemExit("Run this from CallShield-Relay, beside browser_panel.html and start.py.")

import aiohttp
import httpx
from twilio.request_validator import RequestValidator
from xml.etree import ElementTree
from urllib.parse import urlsplit
import uvicorn
from fastapi import FastAPI, HTTPException, Request, Response
from twilio.jwt.access_token import AccessToken
from twilio.jwt.access_token.grants import VoiceGrant
from dashboard import Feed
from phone import build, MAX_CALLS, MAX_SECONDS
from start import TestServer, TTL

POLICY=("default-src 'none'; script-src 'self' 'nonce-{nonce}'; style-src 'unsafe-inline'; "
        "connect-src 'self' wss://voice-js.roaming.twilio.com https://eventgw.twilio.com "
        "https://media.twiliocdn.com https://sdk.twilio.com; "
        "media-src 'self' blob: mediastream: https://media.twiliocdn.com https://sdk.twilio.com; "
        "worker-src 'self' blob:; img-src 'self' data:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'")

class BrowserSession:
    def __init__(self,feed,locale='en-IN',credentials=None,route=None):
        self.route=route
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
    if getattr(session.feed,'groq_enabled',False):
        page=page.replace('Local decisions','Groq voice replies · local safeguards')
    page=page.replace("{logLevel:'error'}","{logLevel:'error',enableImprovedSignalingErrorPrecision:true}")
    page=page.replace("  if(!res.ok)return finish('Test unavailable'", """  if(res.status===503)return finish('Tunnel unavailable','The public route failed. No token used. Check the ROUTE line in PowerShell.');
  if(!res.ok)return finish('Test unavailable'""")
    page=page.replace("Check your internet connection, the Twilio credentials and the Voice logs. Use only the error code when asking for help.",
                      "Check the ROUTE and CALL lines in PowerShell. If there is no CALL line, check Twilio Request Inspector.")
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
        if session.route and session.remaining>0 and session.seconds()>=30:
            if not await session.route.check_before_token():
                raise HTTPException(503,'The tunnel is not ready.')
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

def same_origin(value,port):
    try:
        u=urlsplit(value if '://' in value else 'http://'+value)
        return u.scheme=='http' and u.hostname in ('127.0.0.1','localhost') and u.port==port
    except (AttributeError,TypeError,ValueError):
        return False

def public_host(url):
    if isinstance(url,str) and re.fullmatch(r'https://[a-zA-Z0-9.-]+\.[a-zA-Z]{2,}/?',url):
        return urlsplit(url).hostname

def find_mapping(payload,port):
    for row in payload.get('tunnels',[]):
        if same_origin(row.get('config',{}).get('addr',''),port):
            host=public_host(row.get('public_url'))
            if host:return host

@contextlib.asynccontextmanager
async def ngrok_tunnel(exe,port):
    if not exe:
        raise SystemExit('ROUTE | ngrok not found. Open a fresh PowerShell and run ngrok version, or pass --ngrok with its full path.')
    proc=await asyncio.create_subprocess_exec(exe,'http',f'http://127.0.0.1:{port}',
        '--log=stdout','--log-format=json',stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
        env={k:v for k,v in os.environ.items() if not k.upper().startswith(('TWILIO_','GROQ_'))})
    errors=set()
    logs=[]
    async def read_log():
        while raw:=await proc.stdout.readline():
            text=raw.decode(errors='replace')
            errors.update(re.findall(r'ERR_NGROK_\d+',text))
            try:record=json.loads(text)
            except ValueError:continue
            if not isinstance(record,dict):continue
            if same_origin(record.get('addr',''),port):
                h=public_host(record.get('url'))
                if h:logs.append(h)
    reader=asyncio.create_task(read_log())
    try:
        host=None
        async with httpx.AsyncClient(timeout=1,trust_env=False) as local:
            for _ in range(65):
                await asyncio.sleep(.35)
                if proc.returncode is not None:break
                if logs:
                    host=logs[0]
                    break
                try:
                    r=await local.get('http://127.0.0.1:4040/api/tunnels')
                    if r.status_code==200:host=find_mapping(r.json(),port)
                except (httpx.HTTPError,ValueError,TypeError,AttributeError):
                    pass
                if host:break
        if not host:
            if proc.returncode is not None:
                with contextlib.suppress(asyncio.TimeoutError):await asyncio.wait_for(reader,1)
            code=' '.join(sorted(errors)) or 'no matching HTTPS endpoint found'
            raise SystemExit('ROUTE | ngrok failed - '+code+'. Close previous ngrok windows, check ngrok version and ngrok config check.')
        print('ROUTE | ngrok matched the active CallShield port.',flush=True)
        yield host,proc
    finally:
        if proc.returncode is None:
            with contextlib.suppress(ProcessLookupError):proc.terminate()
            try:await asyncio.wait_for(proc.wait(),4)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()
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

class CheckFailed(Exception):
    """Only static labels or status codes, never credentials or private URLs."""

class Route:
    def __init__(self):
        self.app=None
        self.healthy=secrets.token_urlsafe(18)
        self.host=''
        self.test=True

    async def __call__(self,scope,receive,send):
        if not self.app:
            if scope['type']=='websocket':
                return await send({'type':'websocket.close','code':1008})
            return await Response(status_code=503)(scope,receive,send)
        live=not self.test
        probe=any(k==b'x-callshield-check' and v==self.healthy.encode() for k,v in scope.get('headers',()))
        async def report(event):
            if event['type']=='http.response.start' and scope['path']=='/voice':
                if probe:
                    event.setdefault('headers',[]).append((b'x-callshield-result',self.healthy.encode()))
                elif live:
                    print('CALL | POST /voice HTTP',event['status'],flush=True)
            elif event['type']=='http.response.body' and live and not probe:
                if b'<Reject' in event.get('body',b''):print('CALL | Busy at local session limit.',flush=True)
            elif event['type']=='websocket.accept' and live:
                print('CALL | Relay socket accepted',flush=True)
            elif event['type']=='websocket.close' and event.get('code')==1008 and live:
                print('CALL | Relay refused. Check account token and ticket.',flush=True)
            await send(event)
        await self.app(scope,receive,report)

    async def check_before_token(self):
        # Intentionally unsigned POST. Only a 403 tagged by this exact local
        # server is accepted. No call ticket or browser token is used by this check.
        for _ in range(2):
            try:
                async with httpx.AsyncClient(timeout=5,trust_env=False) as client:
                    r=await client.post('https://'+self.host+'/voice',data={'Check':'route'},
                                        headers={'X-CallShield-Check':self.healthy,'ngrok-skip-browser-warning':'1'})
                if r.status_code==403 and r.headers.get('x-callshield-result')==self.healthy:
                    print('ROUTE | Public path ready. Requesting browser token.',flush=True)
                    return True
                print('ROUTE | Public path failed HTTP',r.status_code,flush=True)
            except httpx.HTTPError as e:
                print('ROUTE | Public path failed',type(e).__name__,flush=True)
            await asyncio.sleep(1)
        return False

async def check_app(route,origin,locale):
    # Isolated loopback fixture, valid only for this check. The live handler
    # is built separately, after these test objects and tickets are discarded.
    phase='POST'
    test_key=secrets.token_hex(32)
    route.app=build(route.host,test_key,'',locale,Feed())
    sign=RequestValidator(test_key).compute_signature
    sid='CA'+secrets.token_hex(16)
    form={'CallSid':sid,'From':'client:local_test','Direction':'inbound'}
    def signed(url,obj):
        return {'X-Twilio-Signature':sign(url,obj),'ngrok-skip-browser-warning':'1'}
    try:
        async with asyncio.timeout(12):
            async with aiohttp.ClientSession(trust_env=False) as session:
                async with session.post(origin+'/voice',data=form,allow_redirects=False,
                                      headers=signed('https://'+route.host+'/voice',form)) as response:
                    if response.status!=200:
                        detail=(await response.content.read(16000)).decode(errors='ignore')
                        found=re.search('ERR_NGROK_[0-9]+',detail)
                        hint=response.headers.get('ngrok-error-code','')
                        code=hint if re.fullmatch('ERR_NGROK_[0-9]+',hint) else (found[0] if found else '')
                        raise CheckFailed('POST /voice HTTP '+str(response.status)+' '+code)
                    body=bytearray()
                    async for part in response.content.iter_chunked(4096):
                        body.extend(part)
                        if len(body)>16384:raise CheckFailed('Unexpectedly large response')
                node=ElementTree.fromstring(body).find('./Connect/ConversationRelay')
                if node is None:raise CheckFailed('Unexpected response at /voice')
                target=node.attrib['url']
                if not target.startswith('wss://'+route.host+'/relay/'):
                    raise CheckFailed('Wrong WebSocket origin')
                socket_url=origin.replace('https://','wss://').replace('http://','ws://')+urlsplit(target).path
                phase='WebSocket'
                async with session.ws_connect(socket_url,headers=signed(target,{})) as ws:
                    await ws.send_json({'type':'setup','callSid':sid})
                    await ws.send_json({'type':'prompt','last':True,'voicePrompt':'goodbye'})
                    if (await ws.receive_json()).get('type')!='end':
                        raise CheckFailed('Unexpected WebSocket response')
    except aiohttp.WSServerHandshakeError as exc:
        raise CheckFailed('WebSocket HTTP '+str(exc.status)) from None
    except (aiohttp.ClientError,TimeoutError,OSError,ValueError,TypeError,AttributeError,KeyError,ElementTree.ParseError) as exc:
        raise CheckFailed(phase+' '+type(exc).__name__) from None
    finally:
        route.app=None

async def public_check(route,locale,tries=5):
    for n in range(tries):
        try:
            await check_app(route,'https://'+route.host,locale)
            print('ROUTE | Public POST + WebSocket PASS. No Twilio call.',flush=True)
            return True
        except CheckFailed as exc:
            print('ROUTE | Public check',n+1,'of',tries,'-',exc,flush=True)
            if n+1<tries:await asyncio.sleep(2)
    return False

def credentials():
    if input('Type CREATE to create a temporary TwiML App and remove it on exit, or Enter to cancel: ').strip()!='CREATE':
        return None
    print('Enter the same upgraded account details privately here. Paste each separately.')
    return (read_field('Account SID starting AC','AC'),read_field('Account Auth Token'),
            read_field('Standard API Key SID starting SK','SK'),read_field('API Key Secret'))

async def ready(route,proc,args,locale):
    if not await public_check(route,locale):
        return False
    if not args.live:
        print('Checks complete. Add --live to run the dashboard after the checks.')
        return True
    cred=await asyncio.to_thread(credentials)
    if not cred:return True
    if proc.returncode is not None:raise SystemExit('The tunnel closed before setup. No app was created.')
    account,auth,key,secret=cred
    # Confirm it is still reachable after credential entry.
    if not await public_check(route,locale,tries=2):
        raise SystemExit('Tunnel stopped responding. No Twilio app was created.')
    feed=Feed()
    feed.groq_enabled=bool(args.groq_key)
    route.app=build(route.host,auth,args.groq_key,locale,feed)
    route.test=False
    try:
        async with httpx.AsyncClient(auth=(key,secret),trust_env=False,timeout=12) as client:
            async with temporary_app(client,account,route.host) as sid:
                session=BrowserSession(feed,locale,(account,key,secret,sid),route)
                await show(session,proc,not args.no_open)
    finally:
        route.app=None
        route.test=True
    return True



async def run(args):
    locale='en-US' if args.us else 'en-IN'
    with reserve() as sock:
        port=sock.getsockname()[1]
        route=Route()
        route.host='selftest.invalid'
        async with serving(route,sock):
            try:
                await check_app(route,'http://127.0.0.1:'+str(port),locale)
            except CheckFailed as exc:
                raise SystemExit('ROUTE | Local check failed - '+str(exc))
            print('ROUTE | Local POST + WebSocket PASS.',flush=True)
            print('ROUTE | Starting ngrok for this port. Leave this window open.',flush=True)
            async with ngrok_tunnel(args.ngrok,port) as (host,proc):
                route.host=host
                if not await ready(route,proc,args,locale):
                    raise SystemExit('ROUTE | Public check failed. No call made. Share only ROUTE messages.')

def read_field(name,prefix=''):
    value=getpass.getpass(name+' (hidden): ').strip()
    if not value or (prefix and not re.fullmatch(prefix+'[0-9a-fA-F]{32}',value)):
        raise SystemExit('Check the '+name+' and run again.')
    return value

async def check_groq_key(key):
    from natural_voice import generate, MODEL, validated
    try:
        pick=await asyncio.wait_for(generate(key,dict(previous=[],steps=[],caller="a recruiter demands a refundable fee before my interview",decision="payment",setting="employment",local_guidance="A job fee is a warning sign. Did you pay?")),timeout=8)
    except httpx.HTTPStatusError as exc:
        raise SystemExit(f"Groq HTTP {exc.response.status_code}. Check API key, model access and quota. No Twilio call.")
    except (httpx.HTTPError,asyncio.TimeoutError,ValueError,TypeError,KeyError,IndexError,AttributeError):
        raise SystemExit("Groq connection or structured response failed. No Twilio call.")
    print(f"Groq generation connected | {MODEL} | no Twilio usage")
    print("Synthetic example |",validated(pick['speech'],[]) or "Local wording guard applied.")

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--live',action='store_true',help='Prompt for a temporary TwiML App only after network checks pass')
    parser.add_argument('--ngrok',default=shutil.which('ngrok'),help='Path to installed ngrok executable')
    parser.add_argument('--us',action='store_true')
    parser.add_argument('--no-open',action='store_true')
    parser.add_argument('--groq',action='store_true',help='Enable Groq speech generation. Alone, run a synthetic check')
    parser.add_argument('--chat',action='store_true',help='Type a rehearsal without ngrok or Twilio')
    args=parser.parse_args()
    if args.chat and args.live:parser.error('Choose --chat or --live')
    args.groq_key=''
    if args.groq:
        if not sys.stdin.isatty():raise SystemExit('Use interactive PowerShell.')
        print('Groq receives filtered text, up to four recent exchanges and local guidance. Filtering can miss secrets. Fictional inputs only.')
        args.groq_key=read_field('Groq API key')
        if not args.groq_key.startswith('gsk_'):raise SystemExit('Check your Groq API key.')
        if args.chat:
            from natural_voice import rehearse
            asyncio.run(rehearse(args.groq_key))
            return
        asyncio.run(check_groq_key(args.groq_key))
        if not args.live:return
    if args.chat:parser.error('Use --chat --groq')
    if args.live and not sys.stdin.isatty():raise SystemExit('Use an interactive PowerShell window for credentials.')
    print('CallShield | Testing the tunnel with temporary synthetic messages only.')
    if args.live:print('Clicking Call CallShield uses credit. Limit of two attempts per run, four minutes each.')
    asyncio.run(run(args))

if __name__=='__main__':
    try:main()
    except KeyboardInterrupt:print('Stopped.')
    except FileNotFoundError:raise SystemExit('Check ngrok and the original browser files in CallShield-Relay.')
    except httpx.HTTPError:raise SystemExit('Twilio API request failed. Check connectivity.')
