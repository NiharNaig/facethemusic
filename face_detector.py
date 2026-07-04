"""
face_detector.py
================
Looks at your webcam, detects the emotion on your face,
and sends it to the Flask server (which passes it to the Arduino).

No TensorFlow needed — uses OpenCV only!

SETUP (run these once inside your venv):
  pip install opencv-python requests numpy

HOW TO USE:
  1. Start the Flask server first:   python3 emotion_buttons.py
  2. Then run this file:             python3 face_detector.py
  3. Look at the camera — your face emotion will control the Arduino!
  4. Press Q in the camera window to quit.
"""

import cv2
import numpy as np
import requests
import urllib.request
import os
import time

# ── Settings ──────────────────────────────────────────────────────────────────
FLASK_URL       = "http://localhost:5000/send"  # where the Flask server is
SEND_EVERY_SECS = 2.0    # only send a new emotion every 2 seconds
MIN_CONFIDENCE  = 0.40   # ignore guesses below 40% confidence

# ── Emotion model — downloads automatically the first time ───────────────────
# This is a small pre-trained model from Microsoft's ONNX model library.
# It knows how to read a face and guess one of 8 emotions.
MODEL_FILE = "emotion_model.onnx"
MODEL_URL  = (
    "https://github.com/onnx/models/raw/main/"
    "validated/vision/body_analysis/emotion_ferplus/"
    "model/emotion-ferplus-8.onnx"
)

if not os.path.exists(MODEL_FILE):
    print("Downloading emotion model — this only happens once, please wait...")
    urllib.request.urlretrieve(MODEL_URL, MODEL_FILE)
    print("Download done!\n")

# ── Load the face detector and the emotion model ──────────────────────────────
# Haar cascade = a fast built-in face finder that comes with OpenCV
face_finder = cv2.CascadeClassifier(
    cv2.data.haarcascades + "haarcascade_frontalface_default.xml"
)

# Load the ONNX emotion model so OpenCV can run it
emotion_net = cv2.dnn.readNetFromONNX(MODEL_FILE)

# The model outputs a score for each of these 8 emotions (in this order!)
MODEL_EMOTIONS = [
    "neutral", "happiness", "surprise", "sadness",
    "anger", "disgust", "fear", "contempt",
]

# ── Map the model's 8 emotions → our 5 Arduino emotions ──────────────────────
EMOTION_MAP = {
    "happiness": "HAPPY",
    "sadness":   "SAD",
    "anger":     "ANGRY",
    "disgust":   "ANGRY",    # disgust is closest to angry
    "fear":      "FEAR",
    "surprise":  "FEAR",     # surprise is closest to fear
    "neutral":   "NEUTRAL",
    "contempt":  "ANGRY",    # contempt is closest to angry
}

# Colors for the box drawn around your face (BGR order for OpenCV)
BOX_COLORS = {
    "HAPPY":   (0, 215, 255),   # gold
    "SAD":     (200, 100, 50),  # blue
    "ANGRY":   (0, 50, 220),    # red
    "FEAR":    (180, 0, 180),   # purple
    "NEUTRAL": (80, 180, 80),   # green
}


def predict_emotion(face_image):
    """
    Given a cropped face image, return (emotion_name, confidence_0_to_1).
    Returns (None, 0) if something goes wrong.
    """
    # Resize the face to 64×64 pixels and convert to grayscale
    # (that's the size the emotion model expects)
    gray = cv2.cvtColor(face_image, cv2.COLOR_BGR2GRAY)
    resized = cv2.resize(gray, (64, 64))

    # Wrap the image in a "blob" — the format the model wants
    blob = cv2.dnn.blobFromImage(resized, scalefactor=1.0, size=(64, 64))

    # Run the model and get the 8 scores
    emotion_net.setInput(blob)
    scores = emotion_net.forward()[0]   # one score per emotion

    # Turn raw scores into percentages using softmax
    exp_scores = np.exp(scores - scores.max())
    probabilities = exp_scores / exp_scores.sum()

    # Find the emotion with the highest score
    best_index = int(np.argmax(probabilities))
    best_label = MODEL_EMOTIONS[best_index]
    confidence = float(probabilities[best_index])

    return best_label, confidence


def send_to_flask(emotion_name):
    """POST the emotion to the Flask server."""
    try:
        response = requests.post(
            FLASK_URL,
            json={"emotion": emotion_name},   # Flask expects {"emotion": "HAPPY"}
            timeout=2,
        )
        print(f"Flask says: {response.json()['message']}")
    except requests.exceptions.ConnectionError:
        print("⚠ Could not reach Flask — is emotion_buttons.py running?")
    except Exception as error:
        print(f"⚠ Error talking to Flask: {error}")


def draw_label(frame, text, x, y, color):
    """Draw a filled box + white text just above the face rectangle."""
    font = cv2.FONT_HERSHEY_SIMPLEX
    (tw, th), _ = cv2.getTextSize(text, font, 0.9, 2)
    cv2.rectangle(frame, (x, y - th - 12), (x + tw + 8, y), color, -1)
    cv2.putText(frame, text, (x + 4, y - 5), font, 0.9, (255, 255, 255), 2)


# ── Open the webcam ───────────────────────────────────────────────────────────
camera = cv2.VideoCapture(0)
if not camera.isOpened():
    print("⚠ Could not open the webcam. Is one plugged in?")
    exit()

print("Camera open! Press Q in the camera window to quit.")
print(f"Sending a new emotion to Flask every {SEND_EVERY_SECS} seconds.\n")

last_sent_time    = 0
last_sent_emotion = ""
screen_label      = "Looking for a face..."

# ── Main loop ─────────────────────────────────────────────────────────────────
while True:
    ok, frame = camera.read()
    if not ok:
        print("⚠ Lost the camera feed.")
        break

    # Flip so it acts like a mirror
    frame = cv2.flip(frame, 1)

    # Convert to grayscale just for face finding (faster)
    gray_frame = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY)

    # Find all faces in the frame
    faces = face_finder.detectMultiScale(
        gray_frame,
        scaleFactor=1.1,    # how much to shrink the image each step
        minNeighbors=6,     # higher = fewer false positives
        minSize=(80, 80),   # ignore tiny blobs
    )

    for (x, y, w, h) in faces:
        # Crop just the face out of the frame
        face_crop = frame[y : y + h, x : x + w]

        # Ask the emotion model what emotion it sees
        model_emotion, confidence = predict_emotion(face_crop)

        # Map to one of our 5 emotions
        our_emotion = EMOTION_MAP.get(model_emotion, "NEUTRAL")
        box_color   = BOX_COLORS[our_emotion]

        # Draw the coloured rectangle around the face
        cv2.rectangle(frame, (x, y), (x + w, y + h), box_color, 3)

        # Draw the label above it
        label = f"{our_emotion}  {int(confidence * 100)}%"
        draw_label(frame, label, x, y, box_color)
        screen_label = label

        # Send to Flask if enough time has passed and confidence is high enough
        now = time.time()
        if now - last_sent_time >= SEND_EVERY_SECS and confidence >= MIN_CONFIDENCE:
            send_to_flask(our_emotion)
            last_sent_time    = now
            last_sent_emotion = our_emotion

    # Status bar at the top of the window
    status = f"Detected: {screen_label}  |  Last sent: {last_sent_emotion or 'nothing yet'}"
    cv2.putText(frame, status, (10, 28), cv2.FONT_HERSHEY_SIMPLEX, 0.6, (255, 255, 255), 2)
    cv2.putText(frame, "Press Q to quit", (10, 54), cv2.FONT_HERSHEY_SIMPLEX, 0.5, (180, 180, 180), 1)

    cv2.imshow("Feel the Music - Face Detector", frame)

    if cv2.waitKey(1) & 0xFF == ord("q"):
        break

# ── Clean up ──────────────────────────────────────────────────────────────────
camera.release()
cv2.destroyAllWindows()
print("Camera closed. Bye!")
