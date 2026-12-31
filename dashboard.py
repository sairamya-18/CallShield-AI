import contextlib, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
import json

# The only caller text in this feed passes through display_text first.
PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CallShield · Phone dashboard</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#f2f6f5;color:#12323b;font:15px/1.48 "Segoe UI",Arial,sans-serif}
header{background:white;border-bottom:1px solid #dae6e3}
nav,main{width:min(1000px,92%);margin:auto}nav,.head,.line{display:flex;align-items:center;justify-content:space-between;gap:12px}
nav{height:70px}nav strong{display:flex;align-items:center;gap:10px;font-size:21px;letter-spacing:-.6px}
svg{width:32px;height:36px}.tag,small,time{font-size:13px;color:#536d70}
#net{background:#e6f5ee;color:#126451;padding:6px 12px;border-radius:18px;font-weight:600;font-size:13px}
#net.off{background:#fff0d9;color:#904426}main{padding:32px 0}
h1,h2,p{margin:0}h1{font-size:clamp(25px,5vw,33px);letter-spacing:-1px}
h2{font-size:18px}p{color:#536b72}.label{font-weight:700;letter-spacing:1.9px;font-size:11px;text-transform:uppercase}
.hero{background:#103744;color:white;padding:24px;border-radius:18px;margin:21px 0 24px;display:grid;grid-template-columns: 1.6fr 1fr 1fr;gap:16px}
.hero .label{color:#98e6cb}.hero b{display:block;margin-top:6px;font-size:22px;line-height:1.28}
.hero div+div{border-left:1px solid #43616c;padding-left:20px}
.card{background:#fff;border:1px solid #dae6e3;border-radius:18px;padding:22px 24px}
.head{padding-bottom:16px;border-bottom:1px solid #dfebe7}
article{padding:17px 0;border-bottom:1px solid #e4edeb;display:grid;grid-template-columns:115px 1fr;gap:15px}
article:last-child{padding-bottom:0;border:0}article strong{display:block}time{font-variant-numeric:tabular-nums}
.line{justify-content:flex-start;flex-wrap:wrap;gap:8px}article p{margin-top:7px;color:#1c3b43;font-size:16px}
.pill{color:#146752;background:#e4f6ef;border-radius:7px;font-size:13px;font-weight:650;padding:3px 9px}
.RECOVER,.EMPTY{background:#fff0de;color:#8e411c}.PRACTICE{background:#f2ebfd;color:#6945a9}
.CLARIFY,.OPEN{background:#e9f4ff;color:#245b82}.END{background:#e5ebec;color:#415059}
footer{margin-top:16px;font-size:13px;color:#536b72}#idle{padding:21px 0 0}#note{margin:0 0 16px;color:#834814}
@media(max-width:650px){.hero{grid-template-columns:1fr 1fr;padding:18px}.hero div:first-child{grid-column:1/-1}
.hero div:nth-child(2){border:0;padding:0}.hero b{font-size:19px}.card{padding:16px}article{grid-template-columns:1fr;gap:6px}
article strong{display:inline;margin-right:10px}.head{align-items:start;flex-wrap:wrap}.line{gap:5px}}
article p{overflow-wrap:anywhere}
.caller{background:#ecf6f3;border-radius:12px;border-left:3px solid #22806d;padding:11px 14px;margin-bottom:13px}
.caller p{font-weight:550;margin-top:4px}
.caller small{color:#286454}
.agent{font-size:13px;font-weight:bold;color:#174455}
#hint{padding:12px 16px;background:#dff5ec;border-radius:10px;margin-bottom:14px;color:#175845}
#mask{cursor:pointer;background:white;color:#125d52;border:1px solid #a8c4bc;padding:7px 11px;border-radius:9px;font-weight:bold}
.head{flex-wrap:wrap} .head small{margin-right:auto}
#privacy{margin:9px 0 16px;font-size:14px} .hide .caller p,.hide .caller small{display:none}.hide .caller:after{content:'Text hidden';display:block;color:#49655f}
</style></head><body><header><nav><strong><svg aria-hidden="true" viewBox="0 0 32 36"><path d="M16 1 30 7V17Q30 28 16 35Q2 28 2 17V7Z" fill="#007865"/><path d="M8 16v4m4-9v13m4-16v19m4-15v10m4-7v4" stroke="white" stroke-width="2" stroke-linecap="round"/></svg>CallShield AI</strong>
<span id="net">Connecting</span></nav></header>
<main><h1>Phone dashboard</h1><p>ConversationRelay &nbsp;·&nbsp; English &nbsp;·&nbsp; ElevenLabs</p>
<section class="hero" aria-live="polite">
<div><span class="label">Latest event</span><b id="state">Waiting for Twilio</b></div>
<div><span class="label">Caller turns</span><b id="turns">0</b></div>
<div><span class="label">Region</span><b id="region">Worldwide</b></div></section>
<p hidden id="note">No recent update. If the call disconnected, check Twilio Voice Logs for its final status.</p>
<div id="hint" hidden><b>Yes or no?</b> Say your answer or press <b>1 for yes</b> or <b>2 for no</b>.</div>
<section class="card"><div class="head"><h2>Conversation</h2><small id="count">Newest first</small><button id="mask" aria-pressed="false">Hide my words</button></div>
<p id="privacy">You’ll see what Twilio heard. Use fictional details only. Some sensitive text is hidden automatically.</p>
<p id="idle">Waiting for a call. Connect the Voice webhook in Twilio, then dial your test number.</p>
<div id="rows"></div></section>
<footer>Times show server processing only. Practice checks look for refusal, hanging up and independent verification. A reply here means the server prepared it. Check Twilio logs for call status. Recognized text can be wrong. Only use fictional details. Masking is imperfect. No audio recording or transcript file is created by this script.</footer></main>
<script>
const $=id=>document.getElementById(id);
function add(parent,tag,text,cls=''){const el=document.createElement(tag);el.textContent=text;el.className=cls;parent.append(el);return el}
let version=-1;
$('mask').onclick=()=>{const hidden=$('rows').classList.toggle('hide'); $('mask').textContent=hidden?'Show my words':'Hide my words';$('mask').setAttribute('aria-pressed',String(hidden))};
async function update(){
 try{
 const res=await fetch('events',{cache:'no-store'});if(!res.ok)throw Error();
 const d=await res.json();$('net').textContent='●  Local feed connected';$('net').className='';
 $('note').hidden=!d.stale;
 if(version!==d.version){
 version=d.version;$('state').textContent=d.state;$('region').textContent=d.region;$('turns').textContent=d.turns;
 $('count').textContent=d.empty+(d.empty===1?' interruption':' interruptions')+' · Newest first';
 $('hint').hidden=!d.events.at(-1)?.choice; $('rows').replaceChildren();$('idle').hidden=d.events.length>0;
 for(const e of d.events.slice().reverse()){
 const row=add($('rows'),'article','');const first=add(row,'div','');add(first,'strong',e.title);add(first,'time',e.time);
 const box=add(row,'div','');
 if(e.heard){const mine=add(box,'div','','caller');add(mine,'small','You · '+e.source);add(mine,'p',e.heard)}
 const meta=add(box,'div','','line');add(meta,'span','CallShield','agent');add(meta,'span',e.mode==='EMPTY'?'Retry prompt':e.mode==='OPEN'?'Greeting':e.mode==='ACK'?'Acknowledged':e.mode[0]+e.mode.slice(1).toLowerCase(),'pill '+e.mode);
 add(meta,'small',e.info);add(box,'p',e.reply);
 }
 }
 }catch(err){$('rows').replaceChildren();$('hint').hidden=true;version=-1;$('state').textContent='Feed stopped';$('count').textContent='View cleared';$('net').textContent='Local feed stopped';$('net').className='off';$('note').hidden=true}
 setTimeout(update,450)
}
update();
</script></body></html>"""


class Feed:
    def __init__(self):
        self.offline = False
        self.rows = []
        self.version = 0
        self.last = time.monotonic()
        self.stop = False

    def reset(self):
        self.rows.clear()
        self.version += 1

    def add(self, title, mode, info, reply, state, region='Worldwide', turn=0, stop=False,
            heard='',source='',choice=False):
        self.last = time.monotonic()
        self.stop = stop
        self.rows.append(dict(title=title, mode=mode, info=info, time=time.strftime('%H:%M:%S'),
                              reply=reply, state=state, region=region, turn=turn,
                              heard=heard,source=source,choice=choice))
        self.version += 1

    def snapshot(self):
        version = self.version
        rows = self.rows[:]
        return dict(version=version,events=rows, turns=max([0]+[e['turn'] for e in rows]),
                    empty=sum(e['mode']=='INTERRUPT' for e in rows),
                    state=rows[-1]['state'] if rows else 'Waiting for Twilio',
                    region=rows[-1]['region'] if rows else 'Worldwide',
                    stale=bool(rows and not self.offline and not self.stop and time.monotonic()-self.last>40))


@contextlib.contextmanager
def dashboard(feed):
    # Bind a different port than cloudflared, with no public route to this page.
    class Local(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass

        def do_GET(self):
            if self.headers.get('Host') != address or self.headers.get('Sec-Fetch-Site')=='cross-site':
                return self.send_error(403)
            if self.path=='/':
                page=PAGE
                if feed.offline:
                    page=page.replace('ConversationRelay &nbsp;·&nbsp; English &nbsp;·&nbsp; ElevenLabs','Offline rehearsal &nbsp;·&nbsp; Type in PowerShell').replace('You’ll see what Twilio heard.', 'You’ll see your typed examples.').replace('Check Twilio logs for call status. Recognized text can be wrong.','').replace('Waiting for a call. Connect the Voice webhook in Twilio, then dial your test number.', 'Waiting for typed input.')
                body,kind=page.encode(),'text/html' 
            elif self.path=='/events':
                body,kind=json.dumps(feed.snapshot()).encode(),'application/json'
            else:
                return self.send_error(404)
            self.send_response(200)
            self.send_header('Content-Type',kind+'; charset=utf-8')
            self.send_header('Content-Length',str(len(body)))
            self.send_header('Cache-Control','no-store')
            self.send_header('X-Content-Type-Options','nosniff')
            self.send_header('Content-Security-Policy',"default-src 'none'; connect-src 'self'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; frame-ancestors 'none'; base-uri 'none'")
            self.end_headers()
            self.wfile.write(body)
    with ThreadingHTTPServer(('127.0.0.1',0),Local) as http:
        address='127.0.0.1:'+str(http.server_port)
        thread=Thread(target=http.serve_forever,daemon=True)
        thread.start()
        try:
            yield 'http://'+address+'/'
        finally:
            http.shutdown()
            thread.join()


