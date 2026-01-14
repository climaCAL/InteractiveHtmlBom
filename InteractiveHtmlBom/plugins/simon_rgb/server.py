# COMMANDES --------------------------------------------------------------------
# Install: sudo apt install python3-flask python3-flask-cors chromium -y
# Run: python3 /home/callme/Systeme_rangement_lumineux/Serveur_flask_bom.py

# MÉTA-DONNÉES -----------------------------------------------------------------
# Simon, 2025-12-18, Projet: Système Rangement Lumineux
# HW: Raspberry Pi 4B, Waveshare 7" LCD (C) 1024x600
# Ver: 1.2.0 (Fix Chromium Path & Display)

# CONCEPTION (SIMON) -----------------------------------------------------------
# 2025-12-18/14:55 : Correction du binaire (/usr/bin/chromium).
# PI : Injection de DISPLAY=:0 pour redirection graphique via SSH.
# PI : Suppression de la dépendance à l'alias 'chromium-browser'.

# IMPLÉMENTATION (IA) ----------------------------------------------------------
# 2025-12-18/14:56 : Utilisation de os.environ pour le contexte d'affichage.
# 2025-12-18/14:57 : Threading Flask/Kiosk pour éviter le blocage IO.

# IMPORTS ----------------------------------------------------------------------
import os
import time
import subprocess
from threading import Thread
from flask import send_from_directory

# CONFIG & CORE ----------------------------------------------------------------


# Chemins absolus
BASE_DIR = os.path.dirname(__file__) 
WEB_DIR = os.path.join(BASE_DIR, "web")
BROWSER_BIN = "/usr/bin/chromium"

def register_routes(app):
    @app.route("/simon-leds")
    def serve_bom():
        return send_from_directory(WEB_DIR, "ibom_production.html")
    
    kiosk_thread = Thread(target=start_kiosk)
    kiosk_thread.daemon = True
    kiosk_thread.start()

    print("[LOG] Routes Flask enregistrées et thread Kiosk démarré.")


def start_kiosk():
    """Lancement Kiosk sur l'écran physique local."""
    time.sleep(3) # Attente boot serveur Flask
    
    # Redirection vers l'écran local :0
    local_env = os.environ.copy()
    local_env["DISPLAY"] = ":0"
    
    try:
        subprocess.Popen([
            BROWSER_BIN,
            "--kiosk",
            "--app=http://127.0.0.1:5000/simon-leds",
            "--noerrdialogs",
            "--disable-infobars",
            "--user-data-dir=/tmp/chromium_kiosk" # Évite les conflits de session
        ], env=local_env)
        print(f"[LOG] Kiosk lancé avec succès via {BROWSER_BIN}")
    except Exception as e:
        print(f"[ERREUR] Échec du lancement Chromium : {e}")
        


