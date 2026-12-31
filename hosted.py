"""Public dial-in only. Run a single worker and replica for the short-lived tickets."""
import os
from urllib.parse import urlsplit
from fastapi import FastAPI
from fastapi.responses import HTMLResponse
from classifier import weights
from phone import build

def create_app():
    origin=(os.getenv('PUBLIC_HOST') or os.getenv('RENDER_EXTERNAL_HOSTNAME')
            or os.getenv('RAILWAY_PUBLIC_DOMAIN') or os.getenv('NF_HOSTS','').split(',')[0]).strip().rstrip('/')
    if '://' in origin:
        u=urlsplit(origin)
        if u.scheme!='https' or u.path or u.query or u.fragment:
            raise ValueError('Set PUBLIC_HOST to your public hostname, without /voice or a query.')
        origin=u.netloc
    number=os.environ.get('TWILIO_NUMBER','').strip()
    token=os.environ.get('TWILIO_AUTH_TOKEN','').strip()
    # Explicit staging is opt-in. Never create voice routes without credentials.
    if (os.getenv("CALLSHIELD_SETUP") == "1" and origin and not (number and token)):
        weights()
        preview=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
        @preview.get('/healthz')
        def setup_health():
            return {'status':'setup','service':'callshield','voice_configured':False}
        @preview.get('/',response_class=HTMLResponse)
        def setup_index():
            return LANDING.replace('Practice guide loaded','Phone access pending').replace(
                'Dial the number in your Devpost testing instructions.', 'The phone line is awaiting configuration.')
        return preview
    if not origin or not number or not token:
        raise ValueError('Set TWILIO_NUMBER, TWILIO_AUTH_TOKEN and the public hostname. See DEPLOY.md.')
    locale=os.getenv('START_LOCALE','en-IN').strip()
    weights()  # Fail readiness on missing model weights, before anyone dials.
    key=os.getenv('GROQ_API_KEY','').strip()
    app=build(origin.lower(),token,key=key,initial=locale,inbound_number=number)
    @app.get('/healthz')
    def health():
        return {'status':'ok','service':'callshield','voice_configured':True,'groq_configured':bool(key)}
    @app.get('/',response_class=HTMLResponse)
    def index():
        return LANDING
    return app

LANDING="""<!doctype html>
<html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>CallShield AI · Voice practice</title>
<style>
*{box-sizing:border-box}body{margin:auto;padding:5vh 6vw;max-width:1100px;background:#f2f7f6;color:#12303a;font:17px/1.55 system-ui}
header,section{display:flex;gap:16px;flex-wrap:wrap}header{justify-content:space-between;align-items:center;margin-bottom:28px}
strong{font-size:22px}small{color:#126853;font-weight:650}main{background:#0d3341;border-radius:26px;color:white;padding:clamp(24px,5vw,60px)}
h1{font-size:clamp(34px,6vw,64px);letter-spacing:-.045em;line-height:1.06;margin:16px 0}
main p{max-width:620px;color:#d3eae7}b{color:#89ecd2;font-size:14px;letter-spacing:.12em}
article{flex:1 1 214px;background:white;border-radius:18px;border:1px solid #dae5e3;padding:22px}
section{margin:20px 0}h2{font-size:19px;margin:0 0 8px}footer{font-size:14px;color:#48616b}
</style>
<header><strong>CallShield AI</strong><small>● &nbsp; Practice guide loaded</small></header>
<main><b>VOICE PRACTICE &nbsp; / &nbsp; TWILIO CONVERSATIONRELAY</b>
<h1>Practice saying no.</h1>
<p>Dial the number in your Devpost testing instructions. Start with a fictional call and leave out names, real codes and bank details.</p></main>
<section>
<article><h2>01 &nbsp; Prevent</h2>“Someone from my bank asked me to share my screen.” Say no when asked if you did it.</article>
<article><h2>02 &nbsp; Practice</h2>Accept the rehearsal. Try “No.” Then try “No. I’ll hang up and contact my bank myself.” Listen for all three skills.</article>
<article><h2>03 &nbsp; Recover</h2>On a fresh call, try “I already shared a code.” Answer the next question and ask for reporting help in India.</article>
</section>
<footer>Say “goodbye” to finish. This page does not place calls. Carrier charges may apply. The AI coach cannot verify identity or act on your accounts. Voice and text providers may process your fictional examples.</footer></html>"""
