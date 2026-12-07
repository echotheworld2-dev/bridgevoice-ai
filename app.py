import os
import json
import base64
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from google import genai
from google.genai import types

app = FastAPI()
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY", ""))
DISCORD_CLIENT_ID = os.environ.get("DISCORD_CLIENT_ID", "")

rooms: dict[str, list[WebSocket]] = {}

HTML_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>BridgeVoice AI</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #1e1f22; color: #f2f3f5; margin: 0; padding: 16px; display: flex; flex-direction: column; height: 100vh; box-sizing: border-box; }
    .header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #313338; padding-bottom: 12px; gap: 10px; flex-wrap: wrap; }
    .brand { display: flex; align-items: center; gap: 10px; }
    .title { font-size: 1.2rem; font-weight: 800; color: #5865f2; }
    .badge { background: #2b2d31; color: #23a55a; font-size: 0.78rem; padding: 4px 8px; border-radius: 6px; font-weight: 700; }
    .controls { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    select, button, input { padding: 8px 12px; border-radius: 8px; border: 1px solid #3f4147; background: #2b2d31; color: white; font-size: 0.9rem; }
    button { background: #5865f2; border: none; font-weight: 700; cursor: pointer; }
    button.active { background: #da373c; }
    #feed { flex: 1; overflow-y: auto; padding: 14px 0; display: flex; flex-direction: column; gap: 10px; }
    .bubble { background: #2b2d31; border-left: 4px solid #5865f2; padding: 10px 14px; border-radius: 8px; }
    .speaker { font-size: 0.78rem; color: #b5bac1; font-weight: 700; margin-bottom: 3px; }
    .translated { font-size: 1.1rem; font-weight: 600; color: #ffffff; }
    .original { font-size: 0.82rem; color: #949ba4; margin-top: 3px; font-style: italic; }
    .chatbar { display: flex; gap: 8px; border-top: 1px solid #313338; padding-top: 10px; }
    .chatbar input { flex: 1; }
  </style>
</head>
<body>
  <div class="header">
    <div class="brand">
      <div class="title">🎙️ BridgeVoice AI</div>
      <div id="statusBadge" class="badge">● Connecting...</div>
    </div>
    <div class="controls">
      <select id="spokenLang">
        <option value="Spanish">Speak: 🇨🇴 Spanish</option>
        <option value="English">Speak: 🇺🇸 English</option>
        <option value="Portuguese">Speak: 🇧🇷 Portuguese</option>
      </select>
      <select id="targetLang">
        <option value="English">Translate → 🇺🇸 English</option>
        <option value="Spanish">Translate → 🇪🇸 Spanish</option>
        <option value="Portuguese">Translate → 🇧🇷 Portuguese</option>
      </select>
      <button id="micBtn" type="button">🎤 Start Live Mic</button>
    </div>
  </div>
  <div id="feed"><div class="original">Speak into your mic OR type below—live translated subtitles appear here for everyone in your party!</div></div>
  <div class="chatbar">
    <input id="textInput" placeholder="Type a message to translate live..." onkeydown="if(event.key==='Enter') sendText()" />
    <button type="button" onclick="sendText()">Send</button>
  </div>

  <script type="module">
    const clientId = "__CLIENT_ID__";
    let roomId = new URLSearchParams(location.search).get("instance_id") || "discord-party-room";
    const displayName = "Member #" + Math.floor(100 + Math.random() * 900);
    const feed = document.getElementById("feed");
    const statusBadge = document.getElementById("statusBadge");
    const micBtn = document.getElementById("micBtn");

    function addNotice(msg, isError = false) {
      const div = document.createElement("div");
      div.className = "original";
      if (isError) div.style.color = "#f23f43";
      div.textContent = msg;
      feed.appendChild(div);
      feed.scrollTop = feed.scrollHeight;
    }

    // Initialize Discord Desktop SDK via /esm proxy mapping
    try {
      if (window.parent !== window && clientId) {
        const { DiscordSDK } = await import("/esm/@discord/embedded-app-sdk");
        const discordSdk = new DiscordSDK(clientId);
        await discordSdk.ready();
        roomId = discordSdk.instanceId || roomId;
        addNotice("✅ Discord Desktop SDK connected!");
      }
    } catch (e) {
      addNotice("SDK Note: " + e.message);
    }

    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const ws = new WebSocket(`${proto}//${location.host}/ws/${roomId}`);
    ws.onopen = () => { statusBadge.textContent = "● Party Connected"; };
    ws.onclose = () => { statusBadge.textContent = "● Reconnecting..."; statusBadge.style.color = "#f0b232"; };

    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      const div = document.createElement("div");
      div.className = "bubble";
      div.innerHTML = `<div class="speaker">${data.user} • ${data.target_lang}</div><div class="translated">${data.translated}</div><div class="original">"${data.original}"</div>`;
      feed.appendChild(div);
      feed.scrollTop = feed.scrollHeight;
    };

    window.sendText = function() {
      const inp = document.getElementById("textInput");
      const txt = inp.value.trim();
      if (!txt || ws.readyState !== WebSocket.OPEN) return;
      ws.send(JSON.stringify({ user: displayName, text: txt, target_lang: document.getElementById("targetLang").value }));
      inp.value = "";
    };

    let isRecording = false;
    let stream = null;
    let loopTimer = null;

    function recordChunk() {
      if (!isRecording || !stream) return;
      const recorder = new MediaRecorder(stream);
      const chunks = [];
      recorder.ondataavailable = (e) => { if (e.data.size > 0) chunks.push(e.data); };
      recorder.onstop = () => {
        const blob = new Blob(chunks, { type: recorder.mimeType || "audio/webm" });
        const reader = new FileReader();
        reader.onloadend = () => {
          const base64Audio = reader.result.split(",")[1];
          if (ws.readyState === WebSocket.OPEN && base64Audio) {
            ws.send(JSON.stringify({
              user: displayName,
              audio: base64Audio,
              mime: blob.type || "audio/webm",
              spoken_lang: document.getElementById("spokenLang").value,
              target_lang: document.getElementById("targetLang").value
            }));
          }
        };
        reader.readAsDataURL(blob);
      };
      recorder.start();
      setTimeout(() => { if (recorder.state === "recording") recorder.stop(); }, 3800);
    }

    micBtn.addEventListener("click", async () => {
      if (!isRecording) {
        try {
          stream = await navigator.mediaDevices.getUserMedia({ audio: true });
          isRecording = true;
          micBtn.textContent = "⏹ Stop Mic";
          micBtn.classList.add("active");
          statusBadge.textContent = "🔴 Listening...";
          addNotice("✅ Microphone active! Speak now...");
          recordChunk();
          loopTimer = setInterval(recordChunk, 4000);
        } catch (err) {
          addNotice("⚠️ Mic notice: " + err.message + " (Tip: Open your Render URL in Chrome to test mic!)", true);
        }
      } else {
        isRecording = false;
        clearInterval(loopTimer);
        if (stream) stream.getTracks().forEach(t => t.stop());
        micBtn.textContent = "🎤 Start Live Mic";
        micBtn.classList.remove("active");
        statusBadge.textContent = "● Party Connected";
      }
    });
  </script>
</body>
</html>
"""

@app.get("/")
async def home():
    return HTMLResponse(HTML_PAGE.replace("__CLIENT_ID__", DISCORD_CLIENT_ID))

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

