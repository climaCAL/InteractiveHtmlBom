#!/usr/bin/env python3
# -*- coding: utf-8 -*-

"""
SYSTEME RANGEMENT LUMINEUX - CONTROLEUR UNIFIÉ (MASTER)
Version : 2.3 (Fix DBus Spam & Permissions)

Hardware : Raspberry Pi + NeoPixels (GPIO18)
Display  : Chromium en mode Kiosk sur l'écran local
Backend  : Flask (Port 5000)

run : sudo python3 /home/callme/Systeme_rangement_lumineux/V3/RGB_BOM.py
"""

import os
import sys
import time
import json
import board
import neopixel
import threading
import subprocess
import logging
import atexit
import shutil
from flask import Flask, jsonify, request, send_from_directory
from flask_cors import CORS

# --- CONFIGURATION SYSTÈME ---
# Chemins
SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
BOM_FILENAME = "ibom_production.html"
BROWSER_BIN = "/usr/bin/chromium"
KIOSK_PROFILE_DIR = "/tmp/chromium_kiosk_master"

# Hardware LED
PIXEL_PIN = board.D18    # GPIO 18
NUM_PIXELS = 300
ORDER = neopixel.GRB
BRIGHTNESS = 0.5

# Serveur
PORT = 5000
HOST = "0.0.0.0"

# Logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - [MASTER] - %(message)s')

# --- VÉRIFICATION ROOT ---
if os.geteuid() != 0:
    logging.error("ERREUR CRITIQUE: Ce script doit être exécuté avec 'sudo' (Accès GPIO).")
    sys.exit(1)

# --- CONTENU HTML DE SECOURS (FALLBACK) ---
FALLBACK_HTML = """<!DOCTYPE html>
<html lang="fr"><head><meta charset="UTF-8"><meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>Contrôle de Secours</title><script src="https://cdn.tailwindcss.com"></script>
<style>body{background-color:#111;color:#eee;font-family:sans-serif;}</style></head>
<body class="p-4 text-center">
<h1 class="text-2xl text-red-500 font-bold mb-4">Mode Secours</h1>
<p class="mb-4">Le fichier <code>ibom_production.html</code> est introuvable.</p>
<button onclick="fetch('/api/toggle',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({command:'all_off'})})" 
class="bg-red-700 p-4 rounded text-xl font-bold w-full">TOUT ÉTEINDRE</button>
</body></html>"""

# --- VARIABLES GLOBALES ---
PIXELS = None
DIRECT_LEDS = {}      
ACTIVE_SEGMENTS = {}  
BLINK_STATE = True
LAST_BLINK_TIME = 0.0

# --- GESTION HARDWARE (LEDS) ---

def init_pixels():
    global PIXELS
    logging.info("Init NeoPixels...")
    try:
        PIXELS = neopixel.NeoPixel(PIXEL_PIN, NUM_PIXELS, brightness=BRIGHTNESS, auto_write=False, pixel_order=ORDER)
        PIXELS.fill((0, 0, 0))
        PIXELS.show()
    except Exception as e:
        logging.critical(f"ECHEC INIT LEDS: {e}")

def clear_strip():
    if PIXELS:
        try:
            PIXELS.fill((0, 0, 0))
            PIXELS.show()
        except: pass

def update_strip_thread():
    """Boucle de rendu (Runs in background thread)"""
    global LAST_BLINK_TIME, BLINK_STATE
    
    logging.info("Moteur de rendu LED démarré.")
    while True:
        if PIXELS is None:
            time.sleep(1)
            continue
            
        now = time.time()
        if now - LAST_BLINK_TIME > 0.25:
            BLINK_STATE = not BLINK_STATE
            LAST_BLINK_TIME = now

        PIXELS.fill((0, 0, 0))
        
        # 1. Rendu Commandes Directes
        if DIRECT_LEDS:
            for index, data in DIRECT_LEDS.items():
                if 0 <= index < NUM_PIXELS:
                    color = data['color']
                    if data.get('blink', False) and not BLINK_STATE:
                        PIXELS[index] = (0, 0, 0)
                    else:
                        PIXELS[index] = color
        
        # 2. Rendu Segments (Compatibilité)
        for config in ACTIVE_SEGMENTS.values():
            idx = config['index_del']
            color = (int(config['r']), int(config['g']), int(config['b']))
            PIXELS[idx] = color

        try:
            PIXELS.show()
        except RuntimeError:
            pass 

        time.sleep(0.03) 

# --- SERVEUR FLASK ---

app = Flask(__name__)
CORS(app) 

@app.route('/')
def serve_main():
    full_path_bom = os.path.join(SCRIPT_DIR, BOM_FILENAME)
    if os.path.exists(full_path_bom):
        logging.info(f"Serving BOM: {full_path_bom}")
        return send_from_directory(SCRIPT_DIR, BOM_FILENAME)
    else:
        logging.warning("BOM introuvable, serving Fallback.")
        return FALLBACK_HTML

@app.route('/<path:filename>')
def serve_static(filename):
    return send_from_directory(SCRIPT_DIR, filename)

# --- API ---

@app.route('/api/set_led', methods=['POST', 'OPTIONS'])
def set_led():
    if request.method == 'OPTIONS': return jsonify({}), 200
    
    data = request.json
    mode = data.get('mode', 'on')
    
    if mode == 'off':
        DIRECT_LEDS.clear()
        return jsonify({"status": "cleared"})

    try:
        index = int(data.get('index'))
        color = tuple(data.get('color', [0, 255, 0])) 
        blink = data.get('blink', False)
        
        DIRECT_LEDS.clear() 
        DIRECT_LEDS[index] = {'color': color, 'blink': blink}
        return jsonify({"status": "success", "led": index})
        
    except (ValueError, TypeError):
        return jsonify({"error": "Index invalide"}), 400

@app.route('/api/toggle', methods=['POST'])
def toggle():
    data = request.json
    cmd = str(data.get('command', '')).lower()
    
    if cmd in ['all_off', 'r']:
        DIRECT_LEDS.clear()
        ACTIVE_SEGMENTS.clear()
        return jsonify({"status": "all_off"})
        
    return jsonify({"status": "ignored"})

@app.route('/api/status', methods=['GET'])
def status():
    return jsonify({"status": "online", "active_leds": list(DIRECT_LEDS.keys())})

# --- GESTION KIOSK (Affichage) ---

def start_kiosk():
    """Lance Chromium en mode plein écran sur l'écran local"""
    time.sleep(5) 
    
    logging.info("Préparation du Kiosk...")

    if os.path.exists(KIOSK_PROFILE_DIR):
        try:
            shutil.rmtree(KIOSK_PROFILE_DIR)
            logging.info("Profil Chromium temporaire nettoyé.")
        except Exception as e:
            logging.warning(f"Impossible de nettoyer le profil Chromium: {e}")

    real_user = os.environ.get('SUDO_USER')
    
    browser_args = [
        "--kiosk",
        f"--app=http://127.0.0.1:{PORT}",
        "--noerrdialogs",
        "--disable-infobars",
        "--check-for-update-interval=31536000",
        "--disable-restore-session-state",
        f"--user-data-dir={KIOSK_PROFILE_DIR}"
    ]

    if real_user:
        logging.info(f"Lancement Chromium en tant qu'utilisateur: {real_user}")
        cmd = ["sudo", "-u", real_user, "env", "DISPLAY=:0", BROWSER_BIN] + browser_args
    else:
        logging.warning("Lancement en tant que ROOT (X11 Auth pourrait échouer)")
        cmd = [BROWSER_BIN, "--no-sandbox"] + browser_args
        os.environ["DISPLAY"] = ":0"
    
    try:
        # Redirection vers /dev/null pour supprimer le spam DBus du terminal
        with open(os.devnull, 'w') as devnull:
            subprocess.Popen(cmd, stderr=devnull, stdout=devnull)
        logging.info("Processus Chromium démarré (Mode Silencieux).")
    except Exception as e:
        logging.error(f"Erreur fatale lancement Chromium: {e}")

# --- MAIN LOOP ---

if __name__ == '__main__':
    logging.info("--- DÉMARRAGE SYSTEME UNIFIÉ ---")
    
    # 1. Hardware
    init_pixels()
    led_thread = threading.Thread(target=update_strip_thread, daemon=True)
    led_thread.start()
    atexit.register(clear_strip)
    
    # 2. Kiosk
    kiosk_thread = threading.Thread(target=start_kiosk, daemon=True)
    kiosk_thread.start()
    
    # 3. Serveur Web (Bloquant)
    try:
        app.run(host=HOST, port=PORT, debug=False, use_reloader=False)
    except KeyboardInterrupt:
        logging.info("Arrêt demandé.")
        clear_strip()