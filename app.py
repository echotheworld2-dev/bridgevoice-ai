import os
import json
import base64
import urllib.request
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse, Response
from google import genai
from google.genai import types

app = FastAPI()
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY", ""))
rooms: dict[str, list[WebSocket]] = {}

@app.get("/discord-sdk.js")
async def get_discord_sdk():
    sdk_url = "https://esm.sh"
    req = urllib.request.Request(sdk_url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=10) as resp:
        js_code = resp.read().decode("utf-8")
    return Response(content=js_code, media_type="application/javascript")

@app.get("/")
async def home():
    with open("index.html", "r", encoding="utf-8") as f:
        return HTMLResponse(f.read())

@app.websocket("/ws/{room_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: str):
    await websocket.accept()
    rooms.setdefault(room_id, []).append(websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            if "text" in msg:
                prompt = f"Translate this casual party chat line naturally into {msg['target_lang']} (output ONLY the translation):\n{msg['text']}"
                res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
                payload = json.dumps({"user": msg["user"], "original": msg["text"], "translated": res.text.strip(), "target_lang": msg["target_lang"]})
                for conn in rooms.get(room_id, []):
                    await conn.send_text(payload)
            elif "audio" in msg:
                audio_bytes = base64.b64decode(msg["audio"])
                prompt = (
                    f"Listen to this short {msg['spoken_lang']} voice clip. "
                    f"If there is no clear speech or only background silence, reply strictly with SILENCE. "
                    f"Otherwise, respond ONLY with valid JSON: {{\"original\": \"exact transcription\", \"translated\": \"natural translation in {msg['target_lang']}\"}}"
                )
                res = client.models.generate_content(
                    model="gemini-3.5-flash-lite",
                    contents=[types.Part.from_bytes(data=audio_bytes, mime_type=msg["mime"]), prompt]
                )
                txt = res.text.strip()
                if "SILENCE" not in txt.upper() and "{" in txt:
                    parsed = json.loads(txt[txt.find("{"):txt.rfind("}") + 1])
                    payload = json.dumps({"user": msg["user"], "original": parsed["original"], "translated": parsed["translated"], "target_lang": msg["target_lang"]})
                    for conn in rooms.get(room_id, []):
                        await conn.send_text(payload)
    except WebSocketDisconnect:
        if websocket in rooms.get(room_id, []):
            rooms[room_id].remove(websocket)
