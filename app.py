import os
import json
from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from google import genai

app = FastAPI()
client = genai.Client(api_key=os.environ.get("GEMINI_API_KEY", ""))

# Keep track of active party rooms and connected users
rooms: dict[str, list[WebSocket]] = {}

HTML_PAGE = """
<!DOCTYPE html>
<html lang="en">
<head>
  <meta charset="UTF-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1.0" />
  <title>BridgeVoice AI — Live Discord Party Translator</title>
  <style>
    body { font-family: system-ui, sans-serif; background: #0f172a; color: #f8fafc; margin: 0; padding: 20px; display: flex; flex-direction: column; height: 100vh; box-sizing: border-box; }
    .header { display: flex; justify-content: space-between; align-items: center; border-bottom: 1px solid #334155; padding-bottom: 12px; gap: 10px; flex-wrap: wrap; }
    .title { font-size: 1.3rem; font-weight: 800; color: #38bdf8; }
    .controls { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; }
    input, select, button { padding: 8px 12px; border-radius: 8px; border: 1px solid #334155; background: #1e293b; color: white; font-size: 0.95rem; }
    button { background: #0284c7; border: none; font-weight: 700; cursor: pointer; }
    button.active { background: #dc2626; animation: pulse 1.5s infinite; }
    @keyframes pulse { 0% { opacity: 1; } 50% { opacity: 0.75; } 100% { opacity: 1; } }
    #feed { flex: 1; overflow-y: auto; padding: 16px 0; display: flex; flex-direction: column; gap: 12px; }
    .bubble { background: #1e293b; border-left: 4px solid #38bdf8; padding: 12px 16px; border-radius: 10px; }
    .speaker { font-size: 0.8rem; color: #94a3b8; font-weight: 700; margin-bottom: 4px; }
    .translated { font-size: 1.15rem; font-weight: 600; color: #ffffff; }
    .original { font-size: 0.85rem; color: #94a3b8; margin-top: 4px; font-style: italic; }
  </style>
</head>
<body>
  <div class="header">
    <div class="title">🎙️ BridgeVoice AI</div>
    <div class="controls">
      <input id="username" placeholder="Your Name" value="Player 1" style="width: 110px;" />
      <select id="spokenLang">
        <option value="es-CO">I speak: 🇨🇴 Spanish</option>
        <option value="en-US">I speak: 🇺🇸 English</option>
        <option value="pt-BR">I speak: 🇧🇷 Portuguese</option>
      </select>
      <select id="targetLang">
        <option value="English">Translate to: 🇺🇸 English</option>
        <option value="Spanish">Translate to: 🇪🇸 Spanish</option>
        <option value="Portuguese">Translate to: 🇧🇷 Portuguese</option>
      </select>
      <button id="micBtn" onclick="toggleMic()">🎤 Start Live Mic</button>
    </div>
  </div>
  <div id="feed"><div class="original">Click "Start Live Mic" and speak—live translated subtitles will appear here for everyone in your party!</div></div>

  <script>
    const proto = location.protocol === "https:" ? "wss:" : "ws:";
    const room = new URLSearchParams(location.search).get("instance_id") || "default-party";
    const ws = new WebSocket(`${proto}//${location.host}/ws/${room}`);
    const feed = document.getElementById("feed");

    ws.onmessage = (event) => {
      const data = JSON.parse(event.data);
      const div = document.createElement("div");
      div.className = "bubble";
      div.innerHTML = `<div class="speaker">${data.user} (${data.target_lang})</div><div class="translated">${data.translated}</div><div class="original">"${data.original}"</div>`;
      feed.appendChild(div);
      feed.scrollTop = feed.scrollHeight;
    };

    const SpeechRecognition = window.SpeechRecognition || window.webkitSpeechRecognition;
    let recognition = null;
    let listening = false;

    function toggleMic() {
      if (!SpeechRecognition) {
        alert("Your browser does not support Speech Recognition. Try Chrome or Edge!");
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
          if (text) {
            ws.send(JSON.stringify({
              user: document.getElementById("username").value || "Guest",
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
    }
  </script>
</body>
</html>
"""

@app.get("/")
async def home():
    return HTMLResponse(HTML_PAGE)

@app.websocket("/ws/{room_id}")
async def websocket_endpoint(websocket: WebSocket, room_id: str):
    await websocket.accept()
    rooms.setdefault(room_id, []).append(websocket)
    try:
        while True:
            raw = await websocket.receive_text()
            msg = json.loads(raw)
            prompt = f"Translate this casual voice chat line naturally into {msg['target_lang']} (keep slang/tone, output ONLY the translation):\n{msg['text']}"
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
        rooms[room_id].remove(websocket)
