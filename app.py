import os
import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from google import genai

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
  <title>BridgeVoice AI — Live Discord Party Translator</title>
  <style>
    body { font-family: 'gg sans', system-ui, sans-serif; background: #1e1f22; color: #f2f3f5; margin: 0; padding: 16px; display: flex; flex-direction: column; height: 100vh; box-sizing: border-box; }
    .header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #313338; padding-bottom: 12px; gap: 10px; flex-wrap: wrap; }
    .brand { display: flex; align-items: center; gap: 10px; }
    .title { font-size: 1.2rem; font-weight: 800; color: #5865f2; }
    .badge { background: #2b2d31; color: #949ba4; font-size: 0.78rem; padding: 4px 8px; border-radius: 6px; font-weight: 600; }
    .controls { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    select, button { padding: 8px 12px; border-radius: 8px; border: 1px solid #3f4147; background: #2b2d31; color: white; font-size: 0.9rem; }
    button { background: #5865f2; border: none; font-weight: 700; cursor: pointer; }
    button.active { background: #da373c; animation: pulse 1.4s infinite; }
    @keyframes pulse { 0% { opacity: 1; } 50% { opacity: 0.75; } 100% { opacity: 1; } }
    #feed { flex: 1; overflow-y: auto; padding: 14px 0; display: flex; flex-direction: column; gap: 10px; }
    .bubble { background: #2b2d31; border-left: 4px solid #5865f2; padding: 10px 14px; border-radius: 8px; }
    .speaker { font-size: 0.78rem; color: #b5bac1; font-weight: 700; margin-bottom: 3px; }
    .translated { font-size: 1.1rem; font-weight: 600; color: #ffffff; }
    .original { font-size: 0.82rem; color: #949ba4; margin-top: 3px; font-style: italic; }
  </style>
</head>
<body>
  <div class="header">
    <div class="brand">
      <div class="title">🎙️ BridgeVoice AI</div>
      <div id="userBadge" class="badge">Connecting...</div>
    </div>
    <div class="controls">
      <select id="spokenLang">
        <option value="es-CO">Speak: 🇨🇴 Spanish</option>
        <option value="en-US">Speak: 🇺🇸 English</option>
        <option value="pt-BR">Speak: 🇧🇷 Portuguese</option>
      </select>
      <select id="targetLang">
        <option value="English">Translate → 🇺🇸 English</option>
        <option value="Spanish">Translate → 🇪🇸 Spanish</option>
        <option value="Portuguese">Translate → 🇧🇷 Portuguese</option>
      </select>
      <button id="micBtn" onclick="toggleMic()">🎤 Start Live Mic</button>
    </div>
  </div>
  <div id="feed"><div class="original">Click "Start Live Mic" and speak—live translated subtitles appear here for everyone in your Discord call!</div></div>

  <script type="module">
    import { DiscordSDK } from "https://esm.sh";

    const clientId = "__CLIENT_ID__";
    let displayName = "Party Member";
    let roomId = new URLSearchParams(location.search).get("instance_id") || "browser-test-room";

    async function initDiscord() {
      try {
        if (window.parent !== window && clientId) {
          const discordSdk = new DiscordSDK(clientId);
          await discordSdk.ready();
          roomId = discordSdk.instanceId || roomId;
          displayName = "Discord User #" + Math.floor(100 + Math.random() * 900);
          document.getElementById("userBadge").textContent = "✅ In Discord Party";
        } else {
          document.getElementById("userBadge").textContent = "🌐 Web Preview Mode";
        }
      } catch (err) {
        console.warn("Discord SDK fallback:", err);
        document.getElementById("userBadge").textContent = "✅ Party Ready";
      }
      connectWebSocket();
    }

    let ws = null;
    function connectWebSocket() {
      const proto = location.protocol === "https:" ? "wss:" : "ws:";
      ws = new WebSocket(`${proto}//${location.host}/ws/${roomId}`);
      const feed = document.getElementById("feed");

      ws.onmessage = (event) => {
        const data = JSON.parse(event.data);
        const div = document.createElement("div");
        div.className = "bubble";
        div.innerHTML = `<div class="speaker">${data.user} • ${data.target_lang}</div><div class="translated">${data.translated}</div><div class="original">"${data.original}"</div>`;
        feed.appendChild(div);
        feed.scrollTop = feed.scrollHeight;
      };
    }

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    let recognition = null;
    let listening = false;

    window.toggleMic = function() {
      if (!SpeechRecognition) {
        alert("Speech Recognition is not supported in this client. Try Discord Desktop or Chrome!");
        return;
      }
      const btn = document.getElementById("micBtn");
      if (!listening) {
        recognition = new SpeechRecognition();
        recognition.lang = document.getElementById("spokenLang").value;
        recognition.continuous = true;
        recognition.interimResults = false;
        recognition.onresult = (e) => {
          const text = e.results[e.results.length - 1][0].transcript.trim();
          if (text && ws && ws.readyState === WebSocket.OPEN) {
            ws.send(JSON.stringify({
              user: displayName,
              text: text,
              target_lang: document.getElementById("targetLang").value
            }));
          }
        };
        recognition.onend = () => { if (listening) recognition.start(); };
        recognition.start();
        listening = true;
        btn.textContent = "⏹ Stop Mic";
        btn.classList.add("active");
      } else {
        listening = false;
        recognition.stop();
        btn.textContent = "🎤 Start Live Mic";
        btn.classList.remove("active");
      }
    };

    initDiscord();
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
            prompt = f"Translate this casual Discord voice chat line naturally into {msg['target_lang']} (preserve slang/tone, output ONLY the translation):\n{msg['text']}"
            res = client.models.generate_content(model="gemini-3.5-flash-lite", contents=prompt)
            payload = json.dumps({
                "user": msg["user"],
                "original": msg["text"],
                "translated": res.text.strip(),
                "target_lang": msg["target_lang"]
            })
            for conn in rooms.get(room_id, []):
                await conn.send_text(payload)
    except WebSocketDisconnect:
        if websocket in rooms.get(room_id, []):
            rooms[room_id].remove(websocket)

