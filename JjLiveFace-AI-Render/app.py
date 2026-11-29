import os, uuid, mimetypes, secrets
from pathlib import Path
from urllib.parse import urlparse
import httpx
from fastapi import FastAPI, UploadFile, File, HTTPException, Header, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

API_BASE = "https://api.fazeswap.com/api/v1"
API_KEY = os.getenv("FAZESWAP_API_KEY", "")
MAX_IMAGE = 45 * 1024 * 1024
MAX_VIDEO = 500 * 1024 * 1024

app = FastAPI(title="JjLiveFace AI")
app.mount("/static", StaticFiles(directory="static"), name="static")

# In-memory signaling relay for the optional OBS Browser Source output.
# Use a single app instance unless this is moved to Redis/pub-sub.
obs_rooms = {}

class LiveStop(BaseModel):
    stop_url: str

def auth_headers():
    if not API_KEY:
        raise HTTPException(503, "Server is not configured. Add FAZESWAP_API_KEY to .env.")
    return {"Authorization": f"Bearer {API_KEY}"}

async def upload_asset(upload: UploadFile, max_bytes: int):
    data = await upload.read(max_bytes + 1)
    if not data or len(data) > max_bytes:
        raise HTTPException(413, "File is empty or exceeds the upload limit.")
    content_type = upload.content_type or mimetypes.guess_type(upload.filename or "")[0] or "application/octet-stream"
    async with httpx.AsyncClient(timeout=120) as client:
        r = await client.post(
            f"{API_BASE}/uploads",
            headers=auth_headers(),
            files={"file": (upload.filename or "upload.bin", data, content_type)}
        )
    if r.is_error:
        raise HTTPException(r.status_code, f"Provider upload failed: {r.text[:500]}")
    return r.json()

@app.get("/")
async def home():
    return FileResponse("static/index.html")

@app.get("/obs")
async def obs_output():
    return FileResponse("static/obs.html")

@app.post("/api/obs-room")
async def create_obs_room():
    room = secrets.token_urlsafe(24)
    obs_rooms[room] = {}
    return {"room": room, "obs_url": f"/obs?room={room}"}

@app.websocket("/ws/obs/{room}/{role}")
async def obs_signaling(websocket: WebSocket, room: str, role: str):
    if role not in {"sender", "receiver"} or room not in obs_rooms:
        await websocket.close(code=1008)
        return
    await websocket.accept()
    obs_rooms[room][role] = websocket
    other_role = "receiver" if role == "sender" else "sender"
    other = obs_rooms[room].get(other_role)
    if other:
        try:
            await other.send_json({"type": "ready"})
        except Exception:
            pass
    try:
        while True:
            message = await websocket.receive_text()
            other = obs_rooms.get(room, {}).get(other_role)
            if other:
                await other.send_text(message)
    except WebSocketDisconnect:
        pass
    finally:
        current = obs_rooms.get(room, {})
        if current.get(role) is websocket:
            current.pop(role, None)
        if not current:
            obs_rooms.pop(room, None)

@app.get("/api/health")
async def health():
    return {"ok": True, "provider_configured": bool(API_KEY)}

@app.post("/api/swap-image")
async def swap_image(target: UploadFile = File(...), face: UploadFile = File(...), consent: bool = Header(False)):
    if not consent:
        raise HTTPException(400, "Confirm you have permission to use both images.")
    target_asset, face_asset = await upload_asset(target, MAX_IMAGE), await upload_asset(face, MAX_IMAGE)
    payload = {"image_key": target_asset["file_key"], "face_key": face_asset["file_key"]}
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(f"{API_BASE}/face-swap-image", headers={**auth_headers(), "Content-Type":"application/json", "Idempotency-Key":str(uuid.uuid4())}, json=payload)
    if r.is_error:
        raise HTTPException(r.status_code, f"Face-swap request failed: {r.text[:500]}")
    return r.json()

@app.post("/api/swap-video")
async def swap_video(target: UploadFile = File(...), face: UploadFile = File(...), consent: bool = Header(False)):
    if not consent:
        raise HTTPException(400, "Confirm you have permission to use both images/videos.")
    target_asset, face_asset = await upload_asset(target, MAX_VIDEO), await upload_asset(face, MAX_IMAGE)
    payload = {"video_key": target_asset["file_key"], "face_key": face_asset["file_key"], "output_resolution_p": 720}
    async with httpx.AsyncClient(timeout=90) as client:
        r = await client.post(f"{API_BASE}/face-swap", headers={**auth_headers(), "Content-Type":"application/json", "Idempotency-Key":str(uuid.uuid4())}, json=payload)
    if r.is_error:
        raise HTTPException(r.status_code, f"Video-swap request failed: {r.text[:500]}")
    return r.json()

@app.get("/api/jobs/{job_id}")
async def job_status(job_id: str, status_url: str):
    parsed = urlparse(status_url)
    # Provider returns a relative status_url; accept that or a strictly allow-listed absolute URL.
    if parsed.scheme or parsed.netloc:
        if parsed.scheme != "https" or parsed.netloc != "api.fazeswap.com":
            raise HTTPException(400, "Invalid provider status URL.")
    if not parsed.path.startswith("/api/v1/jobs/") or ".." in parsed.path:
        raise HTTPException(400, "Invalid provider status URL.")
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.get(f"https://api.fazeswap.com{parsed.path}", headers=auth_headers())
    if r.is_error:
        raise HTTPException(r.status_code, f"Status check failed: {r.text[:400]}")
    return r.json()

@app.post("/api/live-session")
async def live_session(face: UploadFile = File(...), duration_minutes: int = 3, consent: bool = Header(False)):
    if not consent:
        raise HTTPException(400, "Confirm you have permission to use this face image.")
    if duration_minutes < 1 or duration_minutes > 10:
        raise HTTPException(400, "Session duration must be between 1 and 10 minutes.")
    asset = await upload_asset(face, MAX_IMAGE)
    face_url = asset.get("url")
    if not face_url or not face_url.startswith("https://"):
        raise HTTPException(502, "Provider did not return a public HTTPS image URL for live mode.")
    async with httpx.AsyncClient(timeout=60) as client:
        r = await client.post(
            f"{API_BASE}/full-live-swap/session",
            headers={**auth_headers(), "Content-Type":"application/json", "Idempotency-Key":str(uuid.uuid4())},
            json={"duration_minutes": duration_minutes}
        )
    if r.is_error:
        raise HTTPException(r.status_code, f"Could not start live session: {r.text[:500]}")
    data = r.json()
    # Only pass the opaque session object to the browser; never expose the provider API key.
    return {"session_id": data["session_id"], "sdk_url": data["sdk_url"], "session": data["session"],
            "stop_url": data["stop_url"], "prompt": data.get("prompt", ""),
            "reference_image": face_url, "max_duration_sec": data.get("max_duration_sec")}

@app.post("/api/live-stop")
async def live_stop(body: LiveStop):
    parsed = urlparse(body.stop_url)
    if parsed.scheme != "https" or parsed.netloc != "api.fazeswap.com" or not parsed.path.startswith("/api/v1/full-live-swap/") or not parsed.path.endswith("/stop"):
        raise HTTPException(400, "Invalid live-session stop URL.")
    async with httpx.AsyncClient(timeout=30) as client:
        r = await client.post(f"https://api.fazeswap.com{parsed.path}", headers=auth_headers())
    if r.is_error:
        raise HTTPException(r.status_code, f"Could not stop live session: {r.text[:400]}")
    return {"stopped": True}
