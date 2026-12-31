# Deploy the judge line

This service answers a dedicated Twilio Voice number. A browser-only demonstration cannot receive a judge's telephone call. Keep the hosted line running through judging. The local tunnel and browser launcher are separate development tools.

## 1. Phone and account

In the upgraded [Twilio Console](https://console.twilio.com/), confirm ConversationRelay is enabled for the project. Look under Phone Numbers → Manage → Active numbers. If there is no suitable dedicated number, look under Buy a number and filter for Voice. Check eligibility, regulations, balance and recurring costs before purchase. Do not assign the demo to an existing business or personal line. An inbound US local number is one option for US judges.

Keep the full phone number with its country prefix and the account Auth Token private. The server requires the Auth Token for the account that owns this number to verify signatures. The browser SDK's SK key and secret are unnecessary for the hosted service.

## 2. Host the repository

### Render Blueprint for a quick test

1. Put the project files in the root of your GitHub repository. Confirm that render.yaml, Dockerfile, natural_voice.py, model.json and LICENSE appear there.
2. Open the [Render dashboard](https://dashboard.render.com/) and create a Blueprint from this repository. Choose the branch containing render.yaml. Review the free plan before accepting.
3. Enter TWILIO_NUMBER including the plus sign and country code, TWILIO_AUTH_TOKEN from the account owning that number and GROQ_API_KEY in private environment fields. The service detects its public hostname on Render. Keep one instance and one worker. If you need local-only inference, omit the Groq variable in a manual Docker Web Service deployment.
4. Open the deployed /healthz URL. Confirm status ok and groq_configured true. The flag only verifies that a key was provided. Try a real fictional example before sharing.
5. Follow section 3 below. Free instances sleep. Load the homepage just before testing. For reliable unscheduled judge calls, use an always-on service. No account credentials belong in GitHub.

### Always-on alternative

Use one Docker container, one replica, one Uvicorn worker and a public HTTPS endpoint that also supports WSS. The POST and WebSocket must reach the same process because short-lived call tickets are in memory. Keep services awake during testing. Sleeping instances can exceed [Twilio's 15-second webhook timeout](https://www.twilio.com/docs/usage/webhooks/webhooks-connection-overrides).

### Suggested setup on Northflank

1. Check [Sandbox availability and rates](https://northflank.com/pricing). Use the free plan if available within your account's allowance. Confirm any billing or verification requirements before proceeding.
2. Create a project and a **Combined service**. Connect only the CallShield repository and select the branch with this Dockerfile. Choose Dockerfile build with repository root as context and `/Dockerfile` as the file. Leave command override blank.
3. Select one instance. Expose one public HTTP port, **8000**, using HTTP/1.1. The service terminates TLS at its edge. Use the generated HTTPS hostname. External browsers and Twilio use the default HTTPS port.
4. Set the following in runtime variables and secrets. Leave the build variables empty. Never place secret values in the repository, Dockerfile, screenshots, issue tracker or logs.

| Runtime variable | Value |
|---|---|
| TWILIO_AUTH_TOKEN | Account Auth Token stored as a secret |
| TWILIO_NUMBER | Exact full Twilio Voice number including + and country code, without spaces |
| START_LOCALE | Optional. Defaults to en-IN. Use en-US for American English. |
| PUBLIC_HOST | Optional on Northflank with one port. For other hosts use just the public hostname without /voice or a port. |

5. Deploy. The service uses the first hostname in Northflank's NF_HOSTS. If you use a custom hostname, specify PUBLIC_HOST explicitly and use that same host for the webhook. Open the published address followed by `/healthz` and check for status **ok**. Configure that path for an HTTP health check if desired.
6. Use the generated public domain with [public networking](https://northflank.com/docs/v1/application/network/configure-ports) and [runtime secrets](https://northflank.com/docs/v1/application/secure/inject-secrets). Do not use a platform sign-in wall on the webhook. The application verifies Twilio signatures.

### Alternative host

Another always-on Docker service with HTTPS/WSS also works. The app accepts PORT, RENDER_EXTERNAL_HOSTNAME or RAILWAY_PUBLIC_DOMAIN automatically. Set PUBLIC_HOST to override these. [Render Free](https://render.com/docs/free) can sleep after 15 minutes and take about a minute to wake, which risks an unanswered first call. Choose an always-on plan for judging. If deploying as a Python web service instead of Docker, use Python 3.12 and the following build and start commands.

```sh
python -m pip install -r requirements.txt
python -m uvicorn hosted:create_app --factory --host 0.0.0.0 --port "$PORT" --workers 1 --no-access-log --log-level warning --ws-max-size 32768
```

## 3. Route the phone number

Open the dedicated number in Active numbers. Save the previous settings privately. Under Configure → Voice Configuration → A call comes in, choose **Webhook** and **HTTP POST**. Use the public HTTPS address followed by `/voice` exactly once. Save. A normal browser GET to /voice should fail. Only the signature-validated POST should return TwiML. No browser tokens, /events endpoint, TwiML App or cloudflared tunnel are required for this line.

## 4. Verify before publishing

- Check /healthz. This verifies service readiness only.
- From a telephone that can reach the number, place a short real call. A tester in the number's country can help avoid your own international charges. Check carrier prices before dialling. Verify speech, short answers, a practice retry and a clean goodbye. Check that the Twilio call log shows a completed call.
- Try a separate fictional report of an already-shared code and a fictional debit. Interrupt once and verify that the coach stops speaking. Repeat after at least 20 idle minutes. If the public line fails, check Debugger and the server startup status, then the exact hostname, destination, Auth Token, POST method and AI terms. A 403 indicates an invalid signature, destination or direction. Never disable validation to fix it.
- This hosted process allows four concurrent sessions including pending handshakes, four minutes per call and a 65-second inactivity timeout. It has no two-call lifetime cutoff. Keep the number in the judge testing field where possible to reduce unsolicited traffic. Configure balance/usage alerts in your account, review call logs and verify a positive usable balance through judging. The service limits are not an account spending cap.
- After judging, detach the webhook before disabling the service. If you no longer need the rented number, review the release terms and recurring charges before releasing it. Revoke unused keys.
