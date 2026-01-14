# Plugin LED controller for InteractiveHtmlBom
# Simon – Système de rangement lumineux
# Version plugin Flask unique

import board
import neopixel
import time
import sys
import threading
import atexit
import os
import json
from flask import jsonify, request, send_from_directory

# --- CONFIGURATION MATÉRIELLE ---
PIXEL_PIN = board.D18
NUM_PIXELS = 300
ORDER = neopixel.GRB

# --- CONTENU HTML DE SECOURS ---
INDEX_HTML_CONTENT = """<!DOCTYPE html>
<html lang="fr">
<head>
<meta charset="UTF-8">
<title>Rangement Lumineux</title>
<script src="https://cdn.tailwindcss.com"></script>
</head>
<body class="bg-gray-900 text-white p-6">
<h1 class="text-2xl mb-4">Rangement Lumineux</h1>
<div id="status">Chargement...</div>
<script>
async function refresh(){
  try{
    let r = await fetch('/api/status');
    let j = await r.json();
    document.getElementById('status').innerText = "Connecté";
  }catch(e){
    document.getElementById('status').innerText = "Erreur serveur";
  }
}
setInterval(refresh,1000);
refresh();
</script>
</body>
</html>
"""

# --- ETAT GLOBAL ---
ACTIVE_SEGMENTS = {}
DIRECT_LEDS = {}
LAST_BLINK_TIME = 0.0
BLINK_STATE = True
PIXELS = None
LED_THREAD = None

LUMINOUS_STORAGE_CONFIG = [
    {"index_del": 233, "taille_segment": 1, "nom_donne": "Clé USB", "r": 255, "g": 0, "b": 255, "brightness": 0.8, "blink_frequence": 0.5},
]

CONFIG_MAP = {item['nom_donne'].lower(): item for item in LUMINOUS_STORAGE_CONFIG}

# --- LED CORE ---

def init_pixels():
    global PIXELS
    try:
        PIXELS = neopixel.NeoPixel(
            PIXEL_PIN, NUM_PIXELS, brightness=0.5, auto_write=False, pixel_order=ORDER
        )
        PIXELS.fill((0, 0, 0))
        PIXELS.show()
        print("[SIMON_RGB] LEDs initialisées")
    except Exception as e:
        print(f"[SIMON_RGB] ERREUR INIT LED: {e}")

def clear_strip():
    if PIXELS:
        PIXELS.fill((0, 0, 0))
        PIXELS.show()

def update_strip_thread():
    global LAST_BLINK_TIME, BLINK_STATE
    print("[SIMON_RGB] Thread LED actif")

    while True:
        if PIXELS is None:
            time.sleep(1)
            continue

        if time.time() - LAST_BLINK_TIME > 0.5:
            BLINK_STATE = not BLINK_STATE
            LAST_BLINK_TIME = time.time()

        PIXELS.fill((0, 0, 0))
        needs_show = False

        for index, data in DIRECT_LEDS.items():
            if 0 <= index < NUM_PIXELS:
                if data.get('blink') and not BLINK_STATE:
                    continue
                PIXELS[index] = data['color']
                needs_show = True

        for config in ACTIVE_SEGMENTS.values():
            r = int(config['r'] * config['brightness'])
            g = int(config['g'] * config['brightness'])
            b = int(config['b'] * config['brightness'])
            idx = config['index_del']
            length = config.get('taille_segment', 1)

            for i in range(idx, min(idx + length, NUM_PIXELS)):
                PIXELS[i] = (r, g, b)
                needs_show = True

        if needs_show:
            PIXELS.show()

        time.sleep(0.05)

# --- INIT HARDWARE ---

def start_led_system():
    global LED_THREAD
    init_pixels()
    if PIXELS:
        LED_THREAD = threading.Thread(target=update_strip_thread, daemon=True)
        LED_THREAD.start()
        atexit.register(clear_strip)

# --- FLASK PLUGIN ENTRY POINT ---

def init(app):
    print("[SIMON_RGB] Plugin chargé")

    start_led_system()

    # Génération HTML secours
    if not os.path.exists("index.html"):
        try:
            with open("index.html", "w") as f:
                f.write(INDEX_HTML_CONTENT)
        except:
            pass

    @app.after_request
    def after_request(response):
        response.headers['Access-Control-Allow-Origin'] = '*'
        response.headers['Access-Control-Allow-Headers'] = 'Content-Type,Authorization'
        response.headers['Access-Control-Allow-Methods'] = 'GET,PUT,POST,DELETE,OPTIONS'
        return response

    # --- API ROUTES ---

    @app.route('/api/set_led', methods=['POST', 'OPTIONS'])
    def set_led():
        if request.method == 'OPTIONS':
            return jsonify({}), 200

        data = request.json or {}
        mode = data.get('mode', 'on')

        if mode == 'off':
            DIRECT_LEDS.clear()
            ACTIVE_SEGMENTS.clear()
            return jsonify({"status": "all_off"})

        try:
            index = int(data.get('index'))
            length = int(data.get('length', 1))
            color = tuple(data.get('color', [0, 255, 0]))

            DIRECT_LEDS.clear()
            ACTIVE_SEGMENTS.clear()

            for i in range(length):
                if index + i < NUM_PIXELS:
                    DIRECT_LEDS[index + i] = {'color': color, 'blink': False}

            return jsonify({"status": "success", "led": index})
        except Exception as e:
            return jsonify({"status": "error", "message": str(e)}), 400

    @app.route('/api/toggle', methods=['POST', 'OPTIONS'])
    def toggle():
        if request.method == 'OPTIONS':
            return jsonify({}), 200

        data = request.json or {}
        command = str(data.get('command', '')).lower()

        if command in ['all_off', 'r']:
            DIRECT_LEDS.clear()
            ACTIVE_SEGMENTS.clear()
            return jsonify({"status": "cleared"})

        if command.startswith('diagnostic'):
            DIRECT_LEDS.clear()
            ACTIVE_SEGMENTS.clear()
            DIRECT_LEDS[0] = {'color': (255, 0, 0), 'blink': False}
            return jsonify({"status": "diagnostic"})

        if command in CONFIG_MAP:
            cfg = CONFIG_MAP[command]
            key = cfg['nom_donne'].lower()
            if key in ACTIVE_SEGMENTS:
                del ACTIVE_SEGMENTS[key]
            else:
                ACTIVE_SEGMENTS[key] = cfg
            return jsonify({"status": "success"})

        if command.isdigit():
            idx = int(command)
            DIRECT_LEDS.clear()
            ACTIVE_SEGMENTS.clear()
            DIRECT_LEDS[idx] = {'color': (0, 255, 0), 'blink': False}
            return jsonify({"status": "success"})

        return jsonify({"status": "unknown"}), 404

    @app.route('/api/status')
    def status():
        active = [cfg['nom_donne'] for cfg in ACTIVE_SEGMENTS.values()]
        if DIRECT_LEDS:
            active.append("Mode Direct")

        available = list(CONFIG_MAP.keys())
        available += ['diagnostic_rgb', 'diagnostic_grb', 'diagnostic_bgr']

        return jsonify({
            "status": "online",
            "active_segments": active,
            "available_commands": available
        })

    @app.route('/simon')
    def simon_index():
        return send_from_directory(os.getcwd(), 'index.html')

    print("[SIMON_RGB] Routes enregistrées")
