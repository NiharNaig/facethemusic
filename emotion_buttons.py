"""
emotion_buttons.py
==================
A Flask web app with 5 big colored buttons.
Click a button in your browser to send the emotion to your Arduino over USB!

SETUP:
  1. Install the packages (only once):
       pip install flask pyserial
  2. Plug in your Arduino
  3. Run this file:
       python emotion_buttons.py
  4. Open your browser and go to:
       http://localhost:5000
"""

from flask import Flask, request, jsonify
import serial
import time

# ── Serial port settings ──────────────────────────────────────────────────────
PORT      = "/dev/cu.usbmodem101"   # USB port your Arduino is on
BAUD_RATE = 9600                    # Must match Serial.begin() in your Arduino sketch

# ── Each emotion: name, button color, text color ──────────────────────────────
EMOTIONS = [
    {"name": "HAPPY",   "color": "#FFD700", "text": "#333333"},
    {"name": "SAD",     "color": "#4A90D9", "text": "#ffffff"},
    {"name": "ANGRY",   "color": "#E8360A", "text": "#ffffff"},
    {"name": "FEAR",    "color": "#8B00C8", "text": "#ffffff"},
    {"name": "NEUTRAL", "color": "#5DBB63", "text": "#ffffff"},
]

# ── Open the serial connection to the Arduino ─────────────────────────────────
try:
    arduino = serial.Serial(PORT, BAUD_RATE, timeout=1)
    time.sleep(2)          # Wait for the Arduino to finish resetting
    print(f"✓ Connected to Arduino on {PORT}")
except serial.SerialException:
    arduino = None
    print(f"⚠ Could not open {PORT} — check your USB cable")


# ── Create the Flask app ──────────────────────────────────────────────────────
app = Flask(__name__)


@app.route("/")
def index():
    """Serve the main page with the emotion buttons."""

    # Build the HTML for each button from the EMOTIONS list
    buttons_html = ""
    for emotion in EMOTIONS:
        buttons_html += f"""
        <button
            style="background-color: {emotion['color']}; color: {emotion['text']};"
            onclick="sendEmotion('{emotion['name']}')"
        >
            {emotion['name']}
        </button>
        """

    # The full HTML page — one big string
    # The <style> block makes the buttons look big and nice
    # The <script> block sends the emotion to Flask when a button is clicked
    html = f"""
    <!DOCTYPE html>
    <html>
    <head>
        <title>Feel the Music</title>
        <style>
            /* Page background and font */
            body {{
                background-color: #111111;
                display: flex;
                flex-direction: column;
                align-items: center;
                font-family: Arial, sans-serif;
                margin: 0;
                padding: 40px;
            }}

            /* Big title at the top */
            h1 {{
                color: #ffffff;
                font-size: 48px;
                margin-bottom: 40px;
            }}

            /* The row of buttons */
            #button-row {{
                display: flex;
                gap: 20px;
            }}

            /* Every emotion button looks like this */
            button {{
                font-size: 28px;
                font-weight: bold;
                width: 160px;
                height: 120px;
                border: none;
                border-radius: 16px;
                cursor: pointer;
                box-shadow: 0 6px 0 rgba(0,0,0,0.4);
                transition: transform 0.1s, box-shadow 0.1s;
            }}

            /* Button press animation */
            button:active {{
                transform: translateY(4px);
                box-shadow: 0 2px 0 rgba(0,0,0,0.4);
            }}

            /* Status message at the bottom */
            #status {{
                margin-top: 40px;
                color: #cccccc;
                font-size: 20px;
                background: #222222;
                padding: 14px 32px;
                border-radius: 8px;
                min-width: 400px;
                text-align: center;
            }}
        </style>
    </head>
    <body>
        <h1>🎵 Feel the Music</h1>

        <div id="button-row">
            {buttons_html}
        </div>

        <div id="status">Click a button to send an emotion!</div>

        <script>
            // This function runs when you click a button.
            // It sends the emotion name to Flask, which passes it to the Arduino.
            function sendEmotion(name) {{
                fetch("/send", {{
                    method: "POST",
                    headers: {{"Content-Type": "application/json"}},
                    body: JSON.stringify({{emotion: name}})
                }})
                .then(response => response.json())
                .then(data => {{
                    // Show the response message in the status box
                    document.getElementById("status").innerText = data.message;
                }});
            }}
        </script>
    </body>
    </html>
    """
    return html


@app.route("/send", methods=["POST"])
def send():
    """Receive an emotion from the browser and write it to the Arduino."""

    # Read the emotion name out of the request the browser sent
    emotion = request.json.get("emotion", "").upper()

    # Only allow the five emotions we know about
    allowed = [e["name"] for e in EMOTIONS]
    if emotion not in allowed:
        return jsonify({"message": f"Unknown emotion: {emotion}"}), 400

    # Send to the Arduino (or show an error if it's not connected)
    if arduino is None:
        return jsonify({"message": f"⚠ No Arduino — check the USB cable and PORT setting"})

    arduino.write((emotion + "\n").encode())   # '\n' tells Arduino the word is done
    print(f"Sent: {emotion}")
    return jsonify({"message": f"Sent: {emotion} ✓"})


# ── Start the server ──────────────────────────────────────────────────────────
if __name__ == "__main__":
    print("Open your browser and go to http://localhost:5000")
    app.run(debug=False)
