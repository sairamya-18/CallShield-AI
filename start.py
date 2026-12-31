"""Run CallShield offline by default. No automatic dialling or number purchase."""
import argparse, asyncio, contextlib, getpass, os, re, shutil, socket, subprocess, time, unittest
from pathlib import Path
import uvicorn
from dashboard import Feed, dashboard
from phone import build, WELCOME, CLOSE
from dialogue import turn, Engine, Profile, REGIONS, display_text
ROOT = Path(__file__).resolve().parent
TTL = 15 * 60

class TestServer(uvicorn.Server):
    # asyncio.run handles Ctrl+C for the whole app, including tunnel cleanup.
    @contextlib.contextmanager
    def capture_signals(self):
        yield

    def install_signal_handlers(self):  # legacy Uvicorn
        pass


async def live(exe, feed, local_url, token, key, locale):
    if not exe:
        raise SystemExit('Install cloudflared or pass --cloudflared with the full path to its executable.')
    # Reserve a fresh port, never expose the user's existing browser or phone service.
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(('127.0.0.1',0))
        port=sock.getsockname()[1]
        sock.listen(64)
        sock.setblocking(False)
        print('Starting a temporary tunnel for fictional calls. Ctrl+C stops it.',flush=True)
        proc = await asyncio.create_subprocess_exec(exe,'tunnel','--url',f'http://127.0.0.1:{port}',
            env={k:v for k,v in os.environ.items() if k.upper() not in ('TWILIO_AUTH_TOKEN','GROQ_API_KEY')},
            stdout=subprocess.PIPE,stderr=subprocess.STDOUT)
        async def tunnel_url():
            while line := await proc.stdout.readline():
                match=re.search(rb'https://[a-z0-9-]+\.trycloudflare\.com\b',line)
                if match:
                    return match.group().decode()
            raise SystemExit('Cloudflare stopped. Check network access and any existing cloudflared configuration.')
        async def drain():
            while await proc.stdout.read(4096):
                pass
        reader = None
        try:
            try:
                base=await asyncio.wait_for(tunnel_url(),45)
            except asyncio.TimeoutError:
                raise SystemExit('Tunnel startup timed out. Check the network and try again.')
            reader=asyncio.create_task(drain())
            app=build(base.split('://')[1],token,key,locale,feed)
            start_url=base+'/voice'
            server=TestServer(uvicorn.Config(app,access_log=False,log_level='warning',
                                                  ws='auto',ws_max_size=32768,timeout_graceful_shutdown=2,lifespan='off',proxy_headers=False,limit_concurrency=18))
            async def monitor():
                deadline=time.monotonic()+TTL
                while not server.started and proc.returncode is None:
                    await asyncio.sleep(.1)
                if server.started:
                    print('\nLOCAL DASHBOARD - open in your browser:',local_url,flush=True)
                    print('\nTwilio number > A call comes in > Webhook > HTTP POST. Save this temporary URL.\n',
                          start_url,sep='\n',flush=True)
                    print('\nFictional details only. Use 1 for yes or 2 for no on yes/no questions. Two tests, up to 4 minutes each. Tunnel closes in 15 minutes. Restore your webhook afterward.',flush=True)
                    print('Keep this window open. Review the dashboard before pressing Ctrl+C.',flush=True)
                while proc.returncode is None and time.monotonic()<deadline:
                    await asyncio.sleep(1)
                server.should_exit=True
            guard=asyncio.create_task(monitor())
            try:
                await server.serve(sockets=[sock])
            finally:
                guard.cancel()
        finally:
            if proc.returncode is None:
                with contextlib.suppress(ProcessLookupError):
                    proc.terminate()
                try:
                    await asyncio.wait_for(proc.wait(),4)
                except asyncio.TimeoutError:
                    proc.kill()
                    await proc.wait()
            if reader:
                with contextlib.suppress(asyncio.CancelledError,asyncio.TimeoutError):
                    await asyncio.wait_for(reader,2)


def find_tunnel():
    for path in (ROOT/'cloudflared.exe',ROOT.parent/'CallShield-Global-Plus'/'cloudflared.exe',ROOT.parent/'cloudflared.exe'):
        if path.is_file():
            return str(path)
    return shutil.which('cloudflared')

async def chat(locale,feed):
    print("Offline typed rehearsal. Fictional examples only. Type bye to finish.")
    print(WELCOME)
    count=0
    feed.add('Opening','OPEN','Typed rehearsal',WELCOME,'Ready')
    engine,history,profile,drill=Engine(),[],Profile(locale=locale),''
    while True:
        try:
            line=input('You > ').strip()
        except EOFError:
            break
        if not line:continue
        count+=1
        region=REGIONS[profile.region]
        out,history,profile,drill=await turn(engine,line,history,profile,drill)
        done=out['finished']
        feed.add(f'Turn {count}',out['mode'] or 'END',' '.join(['Offline',out.get('score','')]),
                 CLOSE if done else out['reply'],'Rehearsal ended' if done else 'Typed rehearsal',
                 region if done else REGIONS[profile.region],count,stop=done,
                 heard=display_text(line),source='Typed example')
        print(out['mode'] or 'END',out.get('score',''),CLOSE if out['finished'] else out['reply'])
        if done:
            try:input('Review the dashboard. Press Enter to close it.')
            except EOFError:pass
            break

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    mode=parser.add_mutually_exclusive_group()
    mode.add_argument('--live',action='store_true',help='Open a temporary tunnel for inbound Twilio calls')
    mode.add_argument('--chat',action='store_true',help='Rehearse by typing offline')
    parser.add_argument('--us',action='store_true',help='Start with American English instead of Indian English')
    parser.add_argument('--groq',action='store_true',help='Opt in to sending eligible scrubbed turns to Groq on live calls')
    parser.add_argument('--cloudflared',default=find_tunnel(),help='Path to official cloudflared executable')
    args=parser.parse_args()
    locale='en-US' if args.us else 'en-IN'
    if args.chat:
        feed=Feed()
        feed.offline=True
        with dashboard(feed) as url:
            print('Open this local dashboard in your browser',url)
            asyncio.run(chat(locale,feed))
    elif not args.live:
        tests=unittest.defaultTestLoader.discover(str(ROOT))
        result=unittest.TextTestRunner().run(tests)
        if not result.wasSuccessful() or result.skipped or result.testsRun==0:
            raise SystemExit('Check test results before using live calls.')
        print('PASS - offline tests including signed simulated calls. No call made.')
        print('To rehearse by typing, run start.py --chat with the same Python.')
    else:
        if not args.cloudflared:
            raise SystemExit('Use --cloudflared with the full path to your existing cloudflared.exe.')
        print('Inbound test only. Twilio and carrier fees may apply. Enter secrets only in this terminal.')
        token=getpass.getpass('Account Auth Token from Twilio Console (hidden): ').strip()
        if not token:raise SystemExit('No token supplied. Exiting.')
        key=getpass.getpass('Groq API key (hidden, Enter to skip): ').strip() if args.groq else ''
        print('Starting',locale,'with','optional Groq + local model' if key else 'local decisions')
        feed=Feed()
        with dashboard(feed) as local_url:
            asyncio.run(live(args.cloudflared,feed,local_url,token,key,locale))

if __name__=='__main__':
    try:
        main()
    except KeyboardInterrupt:
        print('Stopped.')
    except FileNotFoundError:
        raise SystemExit('Check the cloudflared path and try again.')
