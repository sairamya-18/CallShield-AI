"""Shared signed ConversationRelay handler for local tests and a hosted inbound line."""
import asyncio
import re
import secrets
import time
import xml.etree.ElementTree as XML
from contextlib import suppress
from urllib.parse import parse_qsl

from fastapi import FastAPI, HTTPException, Request, Response, WebSocket, WebSocketDisconnect
from twilio.request_validator import RequestValidator

from context import Engine
from natural_voice import Voice
from detector import inferred_topic

def source_label(out):
    source=out.get('engine','Local rules')
    local='Local classifier + rules' if inferred_topic.get() else 'Local rules'
    if source=='Groq + local ML':
        return 'Groq '+out['model']+' · '+local
    if source=='Local fallback':
        return local+' · '+out.get('routing','Turn error')
    if source=='Local ML':
        return local
    return source

from regional import Profile
from dashboard import Feed
from dialogue import turn, display_text, expects_choice, REGIONS

VOICES = {"en-IN": "mCQMfsqGDT6IDkEKR20a", "en-US": "UgBBYS2sOqTuMpoF3BR0"}
WELCOME = ("Hi, I'm CallShield, an AI scam coach. Use a made-up example and leave out private details. "
           "What did the caller ask you to do?")
CLOSE = "Thanks for practicing. Take care."
MAX_CALLS = 2
MAX_SECONDS = 240

def twiml(host, ticket, initial):
    root=XML.Element("Response")
    relay=XML.SubElement(XML.SubElement(root,"Connect"),"ConversationRelay",
        url=f"wss://{host}/relay/{ticket}",welcomeGreeting=WELCOME,
        language=initial,ttsProvider="ElevenLabs",voice=VOICES[initial],
        transcriptionProvider="Deepgram",speechModel="nova-3-general",
        interruptible="any",reportInputDuringAgentSpeech="any",
        dtmfDetection="true",ignoreBackchannel="false",turnDetection="true",
        turnMinSilence="350",speechTimeout="1800",partialPrompts="false",
        hints="OTP,one time password,screen sharing,share my screen,remote access,UPI,gift card,job fee")
    for code,voice in VOICES.items():
        XML.SubElement(relay,"Language",code=code,ttsProvider="ElevenLabs",voice=voice,
                       transcriptionProvider="Deepgram",speechModel="nova-3-general")
    # Twilio resumes TwiML when the WebSocket sends end. Speak the closing
    # here so an immediate disconnect cannot truncate the last text token.
    XML.SubElement(root,"Say",language=initial).text=CLOSE
    XML.SubElement(root,"Hangup")
    return XML.tostring(root,encoding="unicode")


def build(host, token, key="", initial="en-IN",feed=None, *, inbound_number=None):
    if (not token or not re.fullmatch(r"[a-zA-Z0-9.-]+\.[A-Za-z]{2,}",host)
            or initial not in VOICES):
        raise ValueError("Configure a public hostname, Twilio auth token and supported voice locale.")
    app=FastAPI(docs_url=None,redoc_url=None,openapi_url=None)
    validator=RequestValidator(token)
    tickets={}
    hosted=inbound_number is not None
    if hosted and (feed is not None or not re.fullmatch(r"\+[1-9]\d{7,14}",inbound_number)):
        raise ValueError("Hosted mode requires an E.164 number and no dashboard.")
    # One process owns the one-time WebSocket tickets. Keep local test limits intact.
    capacity=4 if hosted else 1
    occupied=0

    class NoTranscript:
        def reset(self):pass
        def add(self,*args,**kwargs):pass

    feed=NoTranscript() if hosted else (feed or Feed())
    started=0

    def valid(url, params, signature):
        try:
            return bool(signature) and validator.validate(url,params,signature)
        except (TypeError, ValueError):
            return False

    @app.post("/voice")
    async def voice(req:Request):
        if req.url.query:
            raise HTTPException(400)
        raw=bytearray()
        async for part in req.stream():
            if len(raw)+len(part)>32000:
                raise HTTPException(413)
            raw.extend(part)
        try:
            pairs=parse_qsl(raw.decode(),keep_blank_values=True,max_num_fields=256)
        except ValueError:
            raise HTTPException(400)
        params=dict(pairs)
        if len(params)!=len(pairs) or not valid("https://"+host+"/voice",params,req.headers.get("x-twilio-signature")):
            raise HTTPException(403)
        sid=params.get("CallSid")
        if not sid:
            raise HTTPException(400)
        if hosted and (params.get('To')!=inbound_number or params.get('Direction')!='inbound'):
            raise HTTPException(403)
        now=time.monotonic()
        for t,(expiry,_) in list(tickets.items()):
            if expiry<now:
                tickets.pop(t,None)
        if occupied+len(tickets)>=capacity or (not hosted and started>=MAX_CALLS):
            return Response('<Response><Reject reason="busy"/></Response>',media_type="application/xml")
        ticket=secrets.token_urlsafe(24)
        tickets[ticket]=(now+60,sid)
        return Response(twiml(host,ticket,initial),media_type="application/xml",
                        headers={"Cache-Control":"no-store"})

    @app.websocket("/relay/{ticket}")
    async def relay(ws:WebSocket,ticket:str):
        nonlocal occupied, started
        addr=host+"/relay/"+ticket
        sig=ws.headers.get("x-twilio-signature")
        if ws.url.query or ticket not in tickets or not any(
            valid(scheme+addr+slash,{},sig) for scheme in ("wss://","https://") for slash in ("","/")):
            await ws.close(1008)
            return
        expiry,sid=tickets.pop(ticket)
        if expiry < time.monotonic() or occupied>=capacity or (not hosted and started>=MAX_CALLS):
            await ws.close(1008)
            return
        occupied+=1
        voice=Voice(key)
        engine=voice.local
        history=[]
        profile=Profile(locale=initial)
        drill=''
        count=0
        ready=False
        task=None
        receive=None
        status="Call disconnected"
        deadline=time.monotonic()+12

        async def cancel(pending):
            if pending:
                pending.cancel()
                with suppress(asyncio.CancelledError,RuntimeError,WebSocketDisconnect,OSError):
                    await pending

        async def answer(text,source):
            nonlocal history,profile,drill,count
            inferred_topic.set(None)
            begin=time.perf_counter()
            try:
                if key:
                    out,h,p,next_drill=await voice.answer(text,history,profile,drill)
                else:
                    out,h,p,next_drill=await turn(engine,text,history,profile,drill)
            except Exception:
                h,p,next_drill=history,profile,drill
                out=dict(reply="I missed that. Please try again without private details.",
                         mode='CLARIFY',engine='Local fallback',finished=False)
            elapsed=round(1000*(time.perf_counter()-begin),1)
            done=out['finished']
            if done:
                await ws.send_json(dict(type='end'))
            else:
                if profile.locale!=p.locale:
                    await ws.send_json(dict(type='language',ttsLanguage=p.locale,transcriptionLanguage=p.locale))
                await ws.send_json(dict(type='text',token=out['reply'],lang=p.locale,last=True))
            voice.commit(out)
            count+=1
            info=' · '.join(filter(None,[out.get('score'),source_label(out),f'{elapsed} ms' if elapsed else '<0.1 ms']))
            feed.add(f'Turn {count}',out['mode'] or 'END',info,CLOSE if done else out['reply'],
                     'Conversation ended' if done else 'Reply prepared', REGIONS[profile.region if done else p.region],
                     count,stop=done,heard=display_text(text),source=source,
                     choice=not done and not next_drill and expects_choice(h))
            history,profile,drill=h,p,next_drill
            return done

        try:
            await ws.accept()
            while True:
                if receive is None:
                    receive=asyncio.create_task(ws.receive_json())
                tasks={receive}
                if task:tasks.add(task)
                completed,_=await asyncio.wait(tasks,timeout=max(0,min(65,deadline-time.monotonic())),
                                               return_when=asyncio.FIRST_COMPLETED)
                if not completed or time.monotonic()>=deadline:
                    status='Test time limit' if time.monotonic()>=deadline else 'Idle timeout'
                    if ready:await ws.send_json(dict(type='end'))
                    break
                if task in completed:
                    done=task.result()
                    task=None
                    if done:
                        status='Conversation ended'
                        break
                if receive not in completed:continue
                msg=receive.result()
                receive=None
                if not isinstance(msg,dict):break
                kind=msg.get('type')
                if not ready:
                    if kind!='setup' or msg.get('callSid')!=sid:break
                    started+=1
                    ready=True
                    deadline=time.monotonic()+MAX_SECONDS
                    feed.reset()
                    feed.add('Opening','OPEN',initial,WELCOME,'Listening')
                    continue
                if kind in ('error','setup'):
                    status='Relay error. Check Twilio logs'
                    break
                if kind=='interrupt':
                    await cancel(task)
                    task=None
                    feed.add('Interruption','INTERRUPT','Playback interrupted','Listening again.',
                             'Listening',REGIONS[profile.region],count,choice=not drill and expects_choice(history))
                    continue
                if kind=='dtmf':
                    text={'1':'yes','2':'no'}.get(msg.get('digit'))
                    if not text or drill or not expects_choice(history):continue
                    source='Keypad'
                elif kind=='prompt' and msg.get('last') is True:
                    source='Twilio transcript'
                    text=msg.get('voicePrompt')
                    if not isinstance(text,str) or not text.strip() or len(text)>700:
                        await ws.send_json(dict(type='text',token='Please try a short example without private details.',last=True))
                        continue
                else:
                    continue
                await cancel(task)
                task=asyncio.create_task(answer(text.strip(),source))
        except (WebSocketDisconnect,ValueError,RuntimeError,OSError,KeyError):
            pass
        finally:
            occupied-=1
            await cancel(receive)
            await cancel(task)
            if ready and status!='Conversation ended':
                feed.add('Closed','END','Session closed',status,status,REGIONS[profile.region],count,stop=True)
            with suppress(RuntimeError,OSError,WebSocketDisconnect):
                await ws.close()
    return app
