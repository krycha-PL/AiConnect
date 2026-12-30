from pathlib import Path
import httpx
from config import load_config

def send_discord_webhook(url: str, text: str, file_path: Path = None):
    if not url.strip(): return
    try:
        if file_path and file_path.exists():
            with open(file_path, "rb") as f:
                httpx.Client(trust_env=False).post(url.strip(), data={"content": text[:1900]}, files={"file": (file_path.name, f)}, timeout=15.0)
        else:
            httpx.Client(trust_env=False).post(url.strip(), json={"content": text[:1900]}, timeout=10.0)
    except Exception as e:
        print("Discord webhook error:", e)

def send_whatsapp_msg(phone: str, apikey: str, text: str):
    if not phone.strip() or not apikey.strip(): return
    try:
        httpx.Client(trust_env=False).get(
            "https://callmebot.com",
            params={"phone": phone.strip(), "text": text[:1000], "apikey": apikey.strip()},
            timeout=10.0
        )
    except Exception as e:
        print("WhatsApp error:", e)

def notify_all(text: str, file_path: Path = None):
    c = load_config()
    for w in c.get("webhooks", []):
        if not w.get("enabled", True): continue
        if w.get("type") == "Discord":
            send_discord_webhook(w.get("url", ""), text, file_path)
        elif w.get("type") == "WhatsApp":
            send_whatsapp_msg(w.get("phone", ""), w.get("apikey", ""), text)
