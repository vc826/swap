# JjLiveFace AI — cloud-processing starter

This is a deployable starter for a browser-based photo, uploaded-video, and live-camera face-swap app. User devices do not need a GPU. The configured upstream provider performs inference in its cloud.

## Important reality check

- The app is not live on the public internet until you deploy it and configure a provider key.
- FazeSwap is a metered, prepaid API. This is not a free unlimited processing service.
- The live API returns a paid session with a maximum duration/cost. The app defaults to short sessions.
- You need HTTPS in production because browsers only allow camera access on secure origins (localhost is the development exception).
- Do not expose `FAZESWAP_API_KEY` to browser code or commit `.env`.

## Run locally

1. Install Python 3.11+.
2. Copy `.env.example` to `.env`.
3. Add your API key from the provider console to `.env`.
4. Install and run:

```bash
python -m venv .venv
# Windows:
.venv\\Scripts\\activate
# macOS/Linux:
source .venv/bin/activate
pip install -r requirements.txt
uvicorn app:app --reload
```

Open http://localhost:8000

## API provider setup

Create an account and API key through the provider's official console and add prepaid balance as required. Read:
- https://platform.fazeswap.com/api-docs
- https://platform.fazeswap.com/api

The app uses:
- `POST /api/v1/uploads`
- `POST /api/v1/face-swap-image`
- `POST /api/v1/face-swap`
- `GET /api/v1/jobs/{job_id}`
- `POST /api/v1/full-live-swap/session`
- The provider-returned live `stop_url`

The provider SDK is loaded only after the user starts a live session. Its session object is passed through without reshaping. The provider key remains on the server.

## Deploy

Deploy the Dockerfile to a container host that supports HTTPS (for example, Render, Railway, Fly.io, or your own VPS). Set `FAZESWAP_API_KEY` as a secret environment variable. Set a request/body size limit appropriate to your plan. Add authentication, per-user quotas, payment handling, durable job records, and object storage before opening this to the public.

## Before production

This starter intentionally does not include user accounts, billing, abuse reporting, durable media storage, moderation queues, or multi-tenant job isolation. Add those before public launch. Verify provider model licensing, privacy/retention terms, and local biometric/privacy requirements. Require informed consent from everyone depicted; do not use it for non-consensual intimate imagery or deceptive impersonation.

## Troubleshooting

- `503 Server is not configured`: `.env` is missing or key not loaded.
- `402 insufficient_balance`: provider balance is too low.
- Live camera requires HTTPS after deployment.
- If live session start fails, check provider capacity and account eligibility.

## OBS / Zoom virtual-camera output

The live page can publish the processed live stream to an OBS Browser Source using a short-lived, random signaling room. To use it:

1. Start a JjLiveFace AI live swap and copy the OBS source URL shown below the live preview.
2. In OBS, add **Browser** as a source and paste that URL. Set the source dimensions to 1088 × 624 (or your scene size).
3. Wait for the processed video to appear in OBS.
4. In OBS, choose **Start Virtual Camera**.
5. In Zoom (or another meeting app), select **OBS Virtual Camera** as the camera.

This is an OBS-based bridge, not a custom Windows/macOS camera driver. OBS must be installed and its Virtual Camera feature available. The Browser Source uses WebRTC; restrictive networks may require a TURN relay for reliable connectivity. The current signaling relay is in-memory and requires a single application instance; use Redis/pub-sub and a TURN service before horizontally scaling or promising enterprise-grade reliability. Stop the JjLiveFace AI session when finished to stop provider billing.
