"""
app.py  —  Feel the Music (combined web app)
=============================================
One Flask app that does two things:
  • Tab 1 — Buttons: click an emotion to send it to the Arduino
  • Tab 2 — Face Cam: your webcam detects your emotion automatically

The face detection runs entirely in the browser (no Python ML needed).
Flask only handles serial communication with the Arduino.

SETUP (run once inside your venv):
  pip install flask pyserial

HOW TO RUN:
  python3 app.py
  Then open http://localhost:5000 in your browser.

TO SHARE ON YOUR DOMAIN:  see the Cloudflare Tunnel instructions at the bottom.
"""

from flask import Flask, request, jsonify
import serial
import time
import urllib.request
import os

# ── Download face-api.js model files the first time ──────────────────────────
# These are saved to static/weights/ so the browser loads them from localhost
# instead of the internet (much faster, works offline too).
WEIGHTS_DIR = os.path.join(os.path.dirname(__file__), "static", "weights")
WEIGHTS_BASE = "https://raw.githubusercontent.com/justadudewhohacks/face-api.js/master/weights"
WEIGHT_FILES = [
    "tiny_face_detector_model-weights_manifest.json",
    "tiny_face_detector_model-shard1",
    "face_expression_model-weights_manifest.json",
    "face_expression_model-shard1",
]

def download_models():
    os.makedirs(WEIGHTS_DIR, exist_ok=True)
    for filename in WEIGHT_FILES:
        dest = os.path.join(WEIGHTS_DIR, filename)
        if not os.path.exists(dest):
            print(f"  Downloading {filename}...")
            urllib.request.urlretrieve(f"{WEIGHTS_BASE}/{filename}", dest)
    print("✓ Face detection models ready")

print("Checking face detection models...")
download_models()

# ── Arduino serial settings ───────────────────────────────────────────────────
PORT      = "/dev/cu.usbmodem101"
BAUD_RATE = 9600

# ── The five emotions the app knows about ─────────────────────────────────────
EMOTIONS = [
    {"name": "HAPPY",   "color": "#FFD700", "text": "#333333"},
    {"name": "SAD",     "color": "#4A90D9", "text": "#ffffff"},
    {"name": "ANGRY",   "color": "#E8360A", "text": "#ffffff"},
    {"name": "FEAR",    "color": "#8B00C8", "text": "#ffffff"},
    {"name": "NEUTRAL", "color": "#5DBB63", "text": "#ffffff"},
]
ALLOWED_EMOTIONS = {e["name"] for e in EMOTIONS}

# ── Connect to Arduino ────────────────────────────────────────────────────────
try:
    arduino = serial.Serial(PORT, BAUD_RATE, timeout=1)
    time.sleep(2)
    print(f"✓ Arduino connected on {PORT}")
except serial.SerialException:
    arduino = None
    print(f"⚠ Could not open {PORT} — buttons will still work without Arduino")

app = Flask(__name__)


# ── Routes ────────────────────────────────────────────────────────────────────

@app.route("/")
def index():
    """Serve the main page."""

    # Build the HTML for each emotion button
    buttons_html = ""
    for e in EMOTIONS:
        buttons_html += f"""
            <button class="emotion-btn"
                    style="background:{e['color']}; color:{e['text']};"
                    onclick="sendEmotion('{e['name']}')">
                {e['name']}
            </button>"""

    return f"""<!DOCTYPE html>
<html lang="en">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>🎵 Feel the Music</title>

    <!-- face-api.js runs face + emotion detection right in the browser -->
    <script src="https://cdn.jsdelivr.net/npm/face-api.js@0.22.2/dist/face-api.min.js"></script>

    <style>
        /* ── Global ── */
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}

        body {{
            background: #111;
            color: #fff;
            font-family: Arial, sans-serif;
            min-height: 100vh;
            display: flex;
            flex-direction: column;
            align-items: center;
            padding: 32px 16px;
        }}

        h1 {{ font-size: 40px; margin-bottom: 24px; }}

        /* ── Tabs ── */
        .tabs {{
            display: flex;
            gap: 8px;
            margin-bottom: 32px;
        }}

        .tab-btn {{
            font-size: 18px;
            font-weight: bold;
            padding: 10px 32px;
            border: 2px solid #555;
            border-radius: 8px;
            background: #222;
            color: #aaa;
            cursor: pointer;
        }}

        .tab-btn.active {{
            background: #fff;
            color: #111;
            border-color: #fff;
        }}

        .tab {{ display: none; width: 100%; max-width: 900px; }}
        .tab.active {{ display: flex; flex-direction: column; align-items: center; }}

        /* ── Buttons tab ── */
        .button-row {{
            display: flex;
            flex-wrap: wrap;
            gap: 16px;
            justify-content: center;
        }}

        .emotion-btn {{
            font-size: 26px;
            font-weight: bold;
            width: 150px;
            height: 110px;
            border: none;
            border-radius: 14px;
            cursor: pointer;
            box-shadow: 0 6px 0 rgba(0,0,0,0.4);
            transition: transform .1s, box-shadow .1s;
        }}

        .emotion-btn:active {{
            transform: translateY(4px);
            box-shadow: 0 2px 0 rgba(0,0,0,0.4);
        }}

        /* ── Face cam tab ── */
        .cam-wrapper {{
            position: relative;
            width: 640px;
            max-width: 100%;
        }}

        #video {{
            width: 100%;
            border-radius: 12px;
            transform: scaleX(-1);   /* mirror view */
        }}

        /* The canvas sits exactly on top of the video for drawing face boxes */
        /* No flip here — we mirror the x coordinates in JavaScript instead */
        #overlay {{
            position: absolute;
            top: 0; left: 0;
            width: 100%;
            height: 100%;
            border-radius: 12px;
        }}

        #cam-start-btn {{
            margin-bottom: 20px;
            font-size: 20px;
            font-weight: bold;
            padding: 14px 36px;
            background: #5DBB63;
            color: #fff;
            border: none;
            border-radius: 10px;
            cursor: pointer;
        }}

        #cam-start-btn:disabled {{
            background: #444;
            cursor: default;
        }}

        /* ── Shared status bar ── */
        .status {{
            margin-top: 28px;
            font-size: 18px;
            background: #222;
            padding: 12px 28px;
            border-radius: 8px;
            min-width: 320px;
            text-align: center;
            color: #ccc;
        }}

        /* ── Confirmation panel (shown after snapshot) ── */
        #confirm-section {{
            display: none;
            flex-direction: column;
            align-items: center;
            margin-top: 24px;
            gap: 16px;
            width: 100%;
            max-width: 700px;
        }}

        #confirm-result {{
            font-size: 26px;
            font-weight: bold;
            color: #fff;
        }}

        #confirm-result span {{
            padding: 4px 16px;
            border-radius: 8px;
        }}

        #confirm-label {{
            font-size: 16px;
            color: #aaa;
        }}

        /* Small emotion picker buttons in the confirm panel */
        .pick-btn {{
            font-size: 17px;
            font-weight: bold;
            padding: 10px 22px;
            border: 3px solid transparent;
            border-radius: 10px;
            cursor: pointer;
            opacity: 0.6;
            transition: opacity .15s, border-color .15s;
        }}

        .pick-btn.selected {{
            opacity: 1;
            border-color: #fff;
        }}

        /* Big green confirm button */
        #face-the-music-btn {{
            font-size: 26px;
            font-weight: bold;
            padding: 18px 48px;
            background: #1DB954;
            color: #fff;
            border: none;
            border-radius: 14px;
            cursor: pointer;
            box-shadow: 0 6px 0 rgba(0,0,0,0.4);
            transition: transform .1s, box-shadow .1s;
            margin-top: 8px;
        }}

        #face-the-music-btn:active {{
            transform: translateY(4px);
            box-shadow: 0 2px 0 rgba(0,0,0,0.4);
        }}

        /* ── Output toggle buttons ── */
        .output-toggles {{
            display: flex;
            gap: 12px;
        }}

        .out-btn {{
            font-size: 17px;
            font-weight: bold;
            padding: 10px 24px;
            border: 3px solid #555;
            border-radius: 10px;
            background: #222;
            color: #888;
            cursor: pointer;
            transition: all .15s;
        }}

        .out-btn.on {{
            border-color: #fff;
            background: #333;
            color: #fff;
        }}
    </style>
</head>
<body>
    <h1>🎵 Feel the Music</h1>

    <!-- Tab switcher -->
    <div class="tabs">
        <button class="tab-btn active" onclick="showTab('buttons')">🎛 Buttons</button>
        <button class="tab-btn"        onclick="showTab('facecam')">📷 Face Cam</button>
    </div>

    <!-- ── Tab 1: Emotion Buttons ── -->
    <div id="tab-buttons" class="tab active">
        <div class="button-row">
            {buttons_html}
        </div>
        <div class="status" id="btn-status">Click a button to send an emotion!</div>
    </div>

    <!-- ── Tab 2: Face Cam ── -->
    <div id="tab-facecam" class="tab">
        <!-- Step 1: start the camera -->
        <button id="cam-start-btn" onclick="startCamera()">▶ Start Camera</button>

        <!-- Step 2: shown after camera is ready -->
        <button id="cam-detect-btn" onclick="detectOnce()"
                style="display:none; font-size:20px; font-weight:bold;
                       padding:14px 36px; background:#FFD700; color:#333;
                       border:none; border-radius:10px; cursor:pointer; margin-bottom:20px;">
            📸 Detect My Emotion
        </button>

        <div class="cam-wrapper">
            <video id="video" autoplay muted playsinline></video>
            <canvas id="overlay"></canvas>
        </div>

        <div class="status" id="cam-status">Press Start Camera to begin.</div>

        <!-- Shown after the snapshot is taken -->
        <div id="confirm-section">
            <div id="confirm-result">We think you're feeling:
                <span id="confirm-emotion-chip"></span>
            </div>
            <div id="confirm-label">Not right? Pick the correct one:</div>

            <!-- One small button per emotion — click to override -->
            <div class="button-row" id="confirm-picker"></div>

            <!-- Output toggles: choose Arduino, piano, or both -->
            <div style="font-size:15px; color:#aaa; margin-top:4px;">Send to:</div>
            <div class="output-toggles">
                <button class="out-btn on" id="out-arduino" onclick="toggleOutput('arduino')">
                    🤖 Arduino
                </button>
                <button class="out-btn on" id="out-piano" onclick="toggleOutput('piano')">
                    🎹 Browser Piano
                </button>
            </div>

            <!-- The big confirm button -->
            <button id="face-the-music-btn" onclick="faceTheMusic()">
                🎵 Face the Music!
            </button>

            <div class="status" id="confirm-status"></div>
        </div>
    </div>


    <script>
    // ── Tab switching ──────────────────────────────────────────────────────────
    function showTab(name) {{
        document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
        document.querySelectorAll('.tab-btn').forEach(b => b.classList.remove('active'));
        document.getElementById('tab-' + name).classList.add('active');
        event.target.classList.add('active');
    }}

    // ── Shared: send emotion to Flask ─────────────────────────────────────────
    async function sendEmotion(name, statusId = 'btn-status') {{
        try {{
            const res  = await fetch('/send', {{
                method:  'POST',
                headers: {{'Content-Type': 'application/json'}},
                body:    JSON.stringify({{emotion: name}}),
            }});
            const data = await res.json();
            document.getElementById(statusId).innerText = data.message;
        }} catch (e) {{
            document.getElementById(statusId).innerText = '⚠ Could not reach Flask server.';
        }}
    }}

    // ── Face Cam ──────────────────────────────────────────────────────────────

    // face-api.js maps its emotion names → our 5 Arduino emotions
    const EMOTION_MAP = {{
        happy:     'HAPPY',
        sad:       'SAD',
        angry:     'ANGRY',
        disgusted: 'ANGRY',
        fearful:   'FEAR',
        surprised: 'FEAR',
        neutral:   'NEUTRAL',
    }};

    // Box color for each of our emotions
    const BOX_COLORS = {{
        HAPPY:   '#FFD700',
        SAD:     '#4A90D9',
        ANGRY:   '#E8360A',
        FEAR:    '#8B00C8',
        NEUTRAL: '#5DBB63',
    }};

    let modelsLoaded  = false;
    let selectedEmotion = null;   // whichever emotion the user has chosen to confirm

    // All five emotions with their colors — used to build the picker buttons
    const ALL_EMOTIONS = [
        {{name:'HAPPY',   color:'#FFD700', text:'#333'}},
        {{name:'SAD',     color:'#4A90D9', text:'#fff'}},
        {{name:'ANGRY',   color:'#E8360A', text:'#fff'}},
        {{name:'FEAR',    color:'#8B00C8', text:'#fff'}},
        {{name:'NEUTRAL', color:'#5DBB63', text:'#fff'}},
    ];

    async function startCamera() {{
        const startBtn  = document.getElementById('cam-start-btn');
        const detectBtn = document.getElementById('cam-detect-btn');
        const status    = document.getElementById('cam-status');
        const video     = document.getElementById('video');

        // Hide the confirm panel in case it was shown from a previous round
        document.getElementById('confirm-section').style.display = 'none';

        // Load models the first time only
        if (!modelsLoaded) {{
            startBtn.disabled    = true;
            startBtn.textContent = '⏳ Loading models…';
            status.innerText     = 'Loading face detection models (first time takes ~5 seconds)…';
            const MODEL_URL = '/static/weights';
            await faceapi.nets.tinyFaceDetector.loadFromUri(MODEL_URL);
            await faceapi.nets.faceExpressionNet.loadFromUri(MODEL_URL);
            modelsLoaded = true;
        }}

        // Ask for webcam access
        try {{
            video.srcObject = await navigator.mediaDevices.getUserMedia({{video: true}});
        }} catch (e) {{
            status.innerText     = '⚠ Camera access denied. Allow camera in your browser settings.';
            startBtn.disabled    = false;
            startBtn.textContent = '▶ Start Camera';
            return;
        }}

        // Swap Start → Detect button
        startBtn.style.display  = 'none';
        detectBtn.style.display = 'inline-block';
        detectBtn.disabled      = false;
        detectBtn.textContent   = '📸 Detect My Emotion';
        detectBtn.onclick       = detectOnce;
        status.innerText        = 'Camera ready! Press Detect My Emotion when you are ready.';
    }}

    async function detectOnce() {{
        const detectBtn = document.getElementById('cam-detect-btn');
        const status    = document.getElementById('cam-status');
        const video     = document.getElementById('video');
        const canvas    = document.getElementById('overlay');
        const ctx       = canvas.getContext('2d');

        // Countdown so the user has time to pose
        detectBtn.disabled = true;
        for (let i = 3; i >= 1; i--) {{
            status.innerText = `Get ready… ${{i}}`;
            await new Promise(r => setTimeout(r, 1000));
        }}
        status.innerText = '📸 Snap!';

        // Size the canvas to match the video
        canvas.width  = video.videoWidth;
        canvas.height = video.videoHeight;
        ctx.clearRect(0, 0, canvas.width, canvas.height);

        // Detect faces + emotions in this single frame
        const results = await faceapi
            .detectAllFaces(video, new faceapi.TinyFaceDetectorOptions())
            .withFaceExpressions();

        // Stop the camera — we have what we need
        video.srcObject.getTracks().forEach(t => t.stop());
        detectBtn.style.display = 'none';

        if (results.length === 0) {{
            status.innerText = '😕 No face found. Try again with better lighting!';
            document.getElementById('cam-start-btn').style.display = 'inline-block';
            document.getElementById('cam-start-btn').textContent   = '▶ Try Again';
            return;
        }}

        // Use the first (best) face found
        const r           = results[0];
        const {{x, y, width, height}} = r.detection.box;
        const expressions = r.expressions;

        // Find the top emotion and its confidence
        const topFerName = Object.keys(expressions)
            .reduce((a, b) => expressions[a] > expressions[b] ? a : b);
        const confidence = expressions[topFerName];
        const ourEmotion = EMOTION_MAP[topFerName] || 'NEUTRAL';
        const color      = BOX_COLORS[ourEmotion];

        // Draw face box on the frozen frame (mirror the x so it matches the video)
        const drawX = canvas.width - x - width;
        ctx.strokeStyle = color;
        ctx.lineWidth   = 4;
        ctx.strokeRect(drawX, y, width, height);

        const boxLabel = `${{ourEmotion}}  ${{Math.round(confidence * 100)}}%`;
        ctx.font        = 'bold 22px Arial';
        const tw        = ctx.measureText(boxLabel).width;
        ctx.fillStyle   = color;
        ctx.fillRect(drawX, y - 34, tw + 12, 32);
        ctx.fillStyle   = (ourEmotion === 'HAPPY' || ourEmotion === 'NEUTRAL') ? '#333' : '#fff';
        ctx.fillText(boxLabel, drawX + 6, y - 8);

        // ── Show the confirmation panel ───────────────────────────────────────
        selectedEmotion = ourEmotion;
        showConfirmPanel(ourEmotion, confidence);
        status.innerText = 'Confirm the emotion below, then press Face the Music!';
    }}

    function showConfirmPanel(detectedEmotion, confidence) {{
        // Show the "We think you're feeling: HAPPY 95%" chip
        const chip = document.getElementById('confirm-emotion-chip');
        const e    = ALL_EMOTIONS.find(e => e.name === detectedEmotion);
        chip.textContent   = `${{detectedEmotion}}  ${{Math.round(confidence * 100)}}%`;
        chip.style.background = e.color;
        chip.style.color      = e.text;

        // Build the row of small picker buttons
        const picker = document.getElementById('confirm-picker');
        picker.innerHTML = '';
        for (const em of ALL_EMOTIONS) {{
            const btn = document.createElement('button');
            btn.className   = 'pick-btn' + (em.name === detectedEmotion ? ' selected' : '');
            btn.textContent = em.name;
            btn.style.background = em.color;
            btn.style.color      = em.text;
            btn.onclick = () => {{
                // Update selection
                selectedEmotion = em.name;
                picker.querySelectorAll('.pick-btn').forEach(b => b.classList.remove('selected'));
                btn.classList.add('selected');
                // Update the chip to match
                chip.textContent      = em.name;
                chip.style.background = em.color;
                chip.style.color      = em.text;
            }};
            picker.appendChild(btn);
        }}

        // Clear any old confirm status and show the section
        document.getElementById('confirm-status').innerText = '';
        document.getElementById('confirm-section').style.display = 'flex';
    }}

    // ── Output toggle state ───────────────────────────────────────────────────
    const outputOn = {{ arduino: true, piano: true }};

    function toggleOutput(which) {{
        outputOn[which] = !outputOn[which];
        document.getElementById('out-' + which).classList.toggle('on', outputOn[which]);
    }}

    // ── Browser Piano (Web Audio API) ─────────────────────────────────────────
    // Matches the Arduino exactly:
    //   Servo 0 → C,  1 → D,  2 → E,  3 → G,  4 → A
    //   -1 means a rest (silence for that duration)

    // Frequencies for the five servo notes (using the 5th octave for a bright piano sound)
    const SERVO_NOTES = [
        523.25,   // 0 = C5
        587.33,   // 1 = D5
        659.25,   // 2 = E5
        784.00,   // 3 = G5
        880.00,   // 4 = A5
    ];

    // Melodies copied note-for-note from the Arduino sketch.
    // Each entry is [servo_index, duration_ms].  -1 = rest.
    const EMOTION_MELODY = {{
        HAPPY: [
            [0,120],[2,120],[3,120],[4,250],
            [3,120],[2,120],[0,250],
            [2,120],[3,120],[4,350],
        ],
        SAD: [
            [4,450],[3,400],[2,400],
            [1,400],[0,400],
            [-1,150],
            [1,350],[0,600],
        ],
        ANGRY: [
            [0,80],[-1,60],[0,80],[-1,60],
            [2,80],[-1,60],[0,80],[-1,60],
            [3,100],[-1,60],[2,80],[-1,60],
            [0,200],[0,300],
        ],
        FEAR: [
            [0,200],[-1,180],
            [2,300],[-1,200],
            [0,100],[1,400],[-1,100],
            [2,200],[0,500],
        ],
        NEUTRAL: [
            [0,280],[2,280],[3,280],[4,280],
            [3,280],[2,280],[0,500],
        ],
    }};

    function playPianoNote(frequency, durationMs, startTime, audioCtx) {{
        // Each note = oscillator (tone) + gain node (volume shape)
        const osc  = audioCtx.createOscillator();
        const gain = audioCtx.createGain();
        osc.connect(gain);
        gain.connect(audioCtx.destination);

        // Triangle wave is softer and more piano-like than a sine wave
        osc.type = 'triangle';
        osc.frequency.setValueAtTime(frequency, startTime);

        // Quick attack, then fade out over the note's duration
        gain.gain.setValueAtTime(0, startTime);
        gain.gain.linearRampToValueAtTime(0.6, startTime + 0.01);
        gain.gain.exponentialRampToValueAtTime(0.001, startTime + durationMs / 1000);

        osc.start(startTime);
        osc.stop(startTime + durationMs / 1000 + 0.05);
    }}

    // Timing constants — matched to the Arduino sketch values
    const STRIKE_MS = 140;   // how long the note sounds (arm down time)
    const LIFT_MS   = 200;   // pause after each note before the next one (arm lift time)

    function playEmotionMelody(emotionName) {{
        const audioCtx = new (window.AudioContext || window.webkitAudioContext)();
        const melody   = EMOTION_MELODY[emotionName] || EMOTION_MELODY.NEUTRAL;

        let time = audioCtx.currentTime + 0.05;  // small offset so the first note isn't clipped
        for (const [servoIdx, dur] of melody) {{
            if (servoIdx !== -1) {{
                // Play the note for STRIKE_MS — same as how long the servo arm stays down
                playPianoNote(SERVO_NOTES[servoIdx], STRIKE_MS, time, audioCtx);
                // After the note: advance by the melody's own duration + the lift pause
                time += dur / 1000 + LIFT_MS / 1000;
            }} else {{
                // Rest: just wait for the rest's duration (no lift pause — arm never came down)
                time += dur / 1000;
            }}
        }}
    }}

    // ── Face the Music! ───────────────────────────────────────────────────────
    async function faceTheMusic() {{
        if (!selectedEmotion) return;
        if (!outputOn.arduino && !outputOn.piano) {{
            document.getElementById('confirm-status').innerText = '⚠ Pick at least one output above!';
            return;
        }}

        const btn    = document.getElementById('face-the-music-btn');
        const status = document.getElementById('confirm-status');

        btn.disabled    = true;
        btn.textContent = '⏳ Playing…';
        status.innerText = '';

        // Play browser piano immediately (needs to happen inside the click handler)
        if (outputOn.piano) {{
            playEmotionMelody(selectedEmotion);
        }}

        // Send to Arduino via Flask
        if (outputOn.arduino) {{
            await sendEmotion(selectedEmotion, 'confirm-status');
        }} else {{
            status.innerText = `Played ${{selectedEmotion}} on piano 🎹`;
        }}

        btn.textContent = '🎵 Face the Music!';
        btn.disabled    = false;

        // Offer to try again
        const startBtn = document.getElementById('cam-start-btn');
        startBtn.textContent   = '🔄 Try Again';
        startBtn.style.display = 'inline-block';
    }}
    </script>
</body>
</html>
"""


@app.route("/send", methods=["POST"])
def send():
    """Receive an emotion from the browser and write it to the Arduino."""
    emotion = request.json.get("emotion", "").upper().strip()

    if emotion not in ALLOWED_EMOTIONS:
        return jsonify({"message": f"Unknown emotion: {emotion}"}), 400

    if arduino is None:
        return jsonify({"message": "⚠ No Arduino connected"})

    arduino.write((emotion + "\n").encode())
    print(f"→ Arduino: {emotion}")
    return jsonify({"message": f"Sent: {emotion} ✓"})


if __name__ == "__main__":
    print("\n  Open your browser → http://localhost:5000\n")
    # use_reloader=False keeps the serial port from opening twice
    app.run(host="0.0.0.0", port=5000, debug=False, use_reloader=False)
