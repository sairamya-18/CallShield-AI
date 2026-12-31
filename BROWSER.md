# CallShield AI browser calling

The browser lab uses the same model, conversation rules and signed phone endpoints as the dial-in service. It includes the Twilio Voice JavaScript SDK 2.19.2 and its license. No Node.js installation is needed.

## Free microphone test

After the setup in README.md, run the command below in the project root.

```powershell
.\.venv\Scripts\python.exe browser_call.py
```

The dashboard opens automatically. If needed, open the printed local URL in recent desktop Chrome or Edge. Select **Check microphone**, allow access and speak normally for five seconds. This check reads input levels locally. It cannot test transcription, speech quality or network latency. The free preview has no live call button. For free text practice use the original `start.py --chat` command instead. To stop either process, press Ctrl+C in PowerShell.

Optional automated checks use dummy credentials and simulated Twilio API responses. The temporary app messages during these checks come from test fixtures.

```powershell
.\.venv\Scripts\python.exe check_browser.py
```

## Live setup on the upgraded account

1. In [Twilio Console](https://console.twilio.com/) check that you're on the project with the hackathon credits. Open Communications → Voice → Settings → Privacy & Security. Read the Predictive and Generative AI/ML Features Addendum. If you agree, accept and save. In the legacy console look under Voice → Settings → General.
2. Open API keys & tokens and create a **Standard** API key named CallShield Browser in the default US1 region. Keep its SK SID and its one-time secret in a password manager. Use a dedicated key and revoke it when finished with the project. A Restricted key cannot issue Voice SDK tokens.
3. Have your Account SID (AC) and account Auth Token ready from that same project's overview. The account Auth Token validates Twilio webhook signatures. The Standard API key pair is used for the temporary app and short-lived browser tokens. Never send any of these to chat or add them to source files. Share only sanitized error codes.
4. Reuse your trusted cloudflared executable in the current folder, CallShield-Global-Plus next to it, the parent folder, or PATH. If it isn't discovered, pass `--cloudflared "C:\full\path\cloudflared.exe"` using the actual path. [Cloudflare installation](https://developers.cloudflare.com/cloudflare-one/connections/connect-networks/downloads/).

## Automatic ngrok alternative

If the Cloudflare tunnel fails, use an installed and authenticated [ngrok agent](https://ngrok.com/download/windows). Stop any earlier test tunnel and run `.\.venv\Scripts\python.exe relay_ngrok.py --live` from the project root. This starts its own tunnel and matches the current port automatically. The public check runs synthetic POST and WebSocket traffic before requesting credentials. A failed route check uses no Twilio call. Follow the same CREATE and sign-in steps below once the public check passes. Press Ctrl+C in PowerShell when finished. This option replaces the cloudflared requirement for browser tests.

## First call with Cloudflare

Stop preview with Ctrl+C, then run this from CallShield-Relay.

```powershell
.\.venv\Scripts\python.exe browser_call.py --live
```

Type **CREATE** only if you agree to create one temporary TwiML App in your account and remove it on normal exit. Press Enter alone to cancel. The script does not buy a number, change your existing number settings or initiate a call. Enter the four requested values only in the hidden PowerShell prompts. Paste each separately and press Enter. No characters will appear. The app uses a temporary Cloudflare tunnel for signed /voice and /relay endpoints. The dashboard and token service bind to a separate loopback port and stay local.

The browser shows **Ready to call**. Click **Call CallShield** once to begin a billable internet call. Twilio processes microphone audio. No international SIM dialling is needed. Budget for the Voice browser leg plus ConversationRelay. The cost depends on your Twilio account and actual billed usage. Up to two attempts per run, four minutes per call and a 15-minute tunnel window are test controls. They cannot enforce an account spending limit. An attempt is counted when the local service issues a token, even if the subsequent connection fails.

Use headphones and a fictional example. Try “They asked me to share my screen.” Answer “No” to the exposure question and “Yes” to practice. Say “No. I'll hang up and call my bank myself.” End with “Okay, bye.” Watch the transcript, try interrupting once and check that the final answer ends the session. If a short answer gets missed, use the 1 or 2 button during a yes/no question. Keep private details out of all tests. Automatic masking is imperfect. The transcript in this local process is held in memory until the next session or exit. Twilio and service providers may process data under their own policies.

Indian English is the default. For American English start a fresh run with `--live --us`. Local decisions are used in this build. No Groq key is needed. This is a temporary development setup. For a hosted number, follow [DEPLOY.md](DEPLOY.md).

## Finish or troubleshoot

- Click **End call**. Review the dashboard and the usage records in Twilio Console. Press Ctrl+C in PowerShell and wait for the confirmation that the temporary TwiML App was removed. Closing the browser alone leaves the server running. If your PC shuts down, the terminal is killed or cleanup fails, check Twilio's TwiML Apps and remove only the temporary entry whose exact name PowerShell printed.
- If the dashboard link changes, use the latest local URL. Choose **Allow** when your browser requests microphone permission. Avoid opening the HTML file directly.
- If the tunnel fails, check cloudflared and the network. An HTTP 401 during creation usually means the account SID and API key credentials need checking. The Auth Token and API Key Secret are different.
- If the phone service fails after connecting, check Twilio's Voice logs and Debugger for the error code. Verify the same account, Auth Token, AI terms and active tunnel. Keep signature validation enabled.

[Twilio browser calling with ConversationRelay](https://www.twilio.com/en-us/blog/developers/tutorials/product/voice-ai-conversationrelay-twilio-voice-sdk) · [API key setup](https://www.twilio.com/docs/iam/api-keys/keys-in-console) · [ConversationRelay onboarding](https://www.twilio.com/docs/voice/conversationrelay/onboarding) · [Pricing](https://www.twilio.com/en-us/voice/pricing/in)
