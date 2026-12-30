import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
import urllib.parse
import engine, deploy, config

class MobileHandler(BaseHTTPRequestHandler):
    def do_GET(self):
        parsed = urllib.parse.urlparse(self.path)
        qs = urllib.parse.parse_qs(parsed.query)
        msg_info = ""
        if "wol" in qs:
            c = config.load_config()
            if c.get("server_mac"): deploy.wake_on_lan(c["server_mac"], c.get("server_broadcast", "255.255.255.255"))
            msg_info = "⚡ Wysłano sygnał wybudzenia (WoL)!"
        elif "prompt" in qs and qs["prompt"][0].strip():
            projs = engine.list_projects() or [engine.create_project("Mobile")]
            ok, models = engine.fetch_models()
            if ok and models:
                threading.Thread(target=engine.send_chat_message, args=(projs[0]["id"], qs["prompt"][0], models[0], "auto", False), daemon=True).start()
                msg_info = "🚀 Wysłano zadanie do AI na komputerze głównym!"
        html = f"""<html><head><meta name="viewport" content="width=device-width,initial-scale=1"><style>body{{background:#0b1120;color:#fff;font-family:sans-serif;padding:16px}}input,button{{width:100%;padding:14px;margin:8px 0;border-radius:8px;border:none;font-size:16px}}button{{background:#2563eb;color:#fff;font-weight:bold}}.wol{{background:#d97706}}</style></head><body><h2>📱 AiConnect Mobile</h2><p>{msg_info}</p><form><button class="wol" name="wol" value="1">⚡ Wybudź Komputer 64GB VRAM</button></form><form><input name="prompt" placeholder="Wpisz polecenie dla AI..."><button type="submit">📤 Wyślij do AI</button></form></body></html>"""
        self.send_response(200); self.send_header("Content-type", "text/html; charset=utf-8"); self.end_headers()
        self.wfile.write(html.encode("utf-8"))

def start_mobile_bridge(port: int = 8090):
    srv = HTTPServer(("0.0.0.0", port), MobileHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
