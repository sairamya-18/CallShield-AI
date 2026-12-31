# CallShield AI

[Apache 2.0 license](LICENSE) · Twilio Voice AI Hackathon · Track 1

**Practice saying no before the next suspicious call.**

A caller describes a fictional request. CallShield asks what happened, checks whether the caller has already acted, and offers a way to rehearse an exit out loud. If the caller reports a disclosure or payment, it switches to recovery guidance.

> **Caller** — Someone from my bank wants me to share my screen.  
> **Coach** — Keep your screen private. Did you already start sharing it?  
> **Caller** — No.

When the caller accepts practice, the coach uses that screen-sharing request to create a short drill. A bare “No” earns one cue. “No. I'll hang up and call my bank myself” demonstrates all three. Feedback covers refusal, ending the call and independent verification. The checklist uses English phrase patterns and can miss paraphrases or negations.

## Try it

For the dial-in demonstration use the number in the project's testing instructions. Use a fictional scenario. Never read out codes, personal information or account details. You can say “India”, “United States” or “Worldwide” to choose guidance independently of the English voice. Use 1 for yes and 2 for no at binary questions. Say “goodbye” to finish.

| Example | Behavior to check |
|---|---|
| “Someone called me from my bank.” | Ask what the caller requested. |
| “They asked me to share my screen.” → “No.” → “Yes.” | Prevent exposure, then rehearse the same pressure tactic. |
| “No.” → “No. I'll hang up and contact my bank myself.” | Identify missing cues, retry and recognize all three. |
| “They asked for my OTP.” → “Yes.” → “Yes.” → “I'm in India.” | Follow a disclosure through a reported payment and adapt recovery guidance. |
| “No, thank you” after a repeat offer | End cleanly. |

## Deploy the phone line

See [deployment instructions](DEPLOY.md) for the included Render Blueprint and an always-on alternative. The public home page provides rehearsal instructions. Only the configured phone number accepts calls.

## Run locally

Python 3.12 is the tested version. The offline checks and typed conversation need no Twilio credentials. In Windows PowerShell, open the folder containing this README and run the following commands.

```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe start.py
.\.venv\Scripts\python.exe check_browser.py
.\.venv\Scripts\python.exe start.py --chat
```

On macOS or Linux use `python3 -m venv .venv` and substitute `.venv/bin/python` in the remaining steps. The two test commands simulate Twilio requests and app setup. No Twilio call occurs. The chat command prints a loopback URL for the transcript. Enter your lines in the terminal.

- [Browser voice lab](BROWSER.md) covers the local microphone check and optional billable WebRTC calls with Twilio Voice SDK.
- [Deploy a dedicated phone line](DEPLOY.md) covers the hosted service, phone configuration, limitations and live checks.
- Use `python evaluate_topics.py` to reproduce the synthetic topic evaluation.

## Architecture

![How a voice request reaches the decision engine and returns through ConversationRelay](architecture.png)

Twilio requests TwiML over a signed HTTPS POST. CallShield supplies a one-use WebSocket address. The service validates the handshake and matches the call SID before accepting final speech prompts. ConversationRelay handles Deepgram transcription, ElevenLabs speech, turn-taking and interruption events. The agent cancels a pending reply on interruption, and ignores unfinished transcripts. The final sign-off uses a separate TwiML Say before hanging up.

The local model suggests one of six topics. Rules interpret disclosure, negation, short answers and the last four action labels. “They sent me a code” and “I sent them a code” need different follow-ups. A topic score alone cannot establish payment or loss. The default path uses controlled local wording. With `python relay_ngrok.py --live --groq` the model writes spoken replies from filtered caller text, recent decisions, up to four recent eligible exchanges and the local guidance. Use `python relay_ngrok.py --chat --groq` to rehearse the same response logic without a Twilio call. Enter credentials only at the hidden prompts. Up to eight generation attempts per session, plus a synthetic connectivity check on live launch. Generated statements pass heuristic safety and repetition checks. Local logic retains critical questions, practice scores, recovery guidance and session controls. Speech may still contain errors. Filtering can miss personal data. Use fictional examples only. The hosted line uses Groq when GROQ_API_KEY is configured and local replies otherwise.

## Model and evaluation

The runtime classifier uses TF-IDF word features and balanced multinomial logistic regression. The repository contains the exported weights, training code and authored synthetic examples. There are 144 training utterances, 24 per topic. On 48 separate synthetic prompts the topic classifier matched 43 labels. It missed two pressure examples and three ordinary messages. These are development results. They do not estimate real-world fraud detection, speech recognition accuracy or caller outcomes.

For optional retraining, use a separate working copy because training rewrites model.json. Install `requirements-ml.txt` into the Python environment and run `python train.py`. The exporter checks probability parity with scikit-learn. The voice server does not require scikit-learn.

## Privacy, scope and licensing

CallShield is an English-language practice prototype. It cannot identify a caller, inspect a bank account, block calls, reverse payments or replace professional support. The local dashboard displays masked transcripts in memory. Masking is imperfect. The public server does not expose the local dashboard, issue browser tokens, save audio or write application transcript files. Speech, call and infrastructure providers may process or retain data according to their policies. Use fictional examples throughout.

The code is distributed under [Apache 2.0](LICENSE). The included Twilio Voice JavaScript SDK 2.19.2 distribution and third-party notices are in [TWILIO-LICENSE.md](TWILIO-LICENSE.md). Relevant references include [ConversationRelay](https://www.twilio.com/docs/voice/conversationrelay), the [Indian Cyber Crime Portal](https://cybercrime.gov.in/) and [ReportFraud.ftc.gov](https://reportfraud.ftc.gov/).
