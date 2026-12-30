import sys, json
from pathlib import Path

BASE_DIR = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) else Path(r"C:\AI_System")
WORKSPACES_DIR = BASE_DIR / "my_projects"
CONFIG_FILE = BASE_DIR / "native_config.json"
VENV_PYTHON = str(BASE_DIR / "app" / "venv" / "Scripts" / "python.exe")

WORKSPACES_DIR.mkdir(parents=True, exist_ok=True)

DEFAULT_CONFIG = {
    "ollama_url": "http://127.0.0.1:11434",
    "github_token": "",
    "github_auto_push_verified": True,
    "server_mac": "",
    "webhooks": [],
    "discord_webhook": "",
    "whatsapp_phone": "",
    "whatsapp_apikey": "",
    "server_broadcast": "255.255.255.255",
    "app_title": "⚡ AI Studio — Stacja Robocza",
    "app_icon": "",
    "user_name": "Tworca",
    "appearance_mode": "Dark",
    "color_theme": "blue",
    "font_size": 13,
    "editor_font_size": 13,
    "temperature": 0.7,
    "num_ctx": 16384,
    "top_p": 0.9,
    "custom_system_prompt": "",
    "allowed_apps": [],
    "bg_image": "",
    "c_bg": "#111827",
    "c_btn": "#2563eb",
    "c_chat": "#0f172a",
    "c_editor": "#090d16",
    "c_topbar": "#1e293b",
    "btn_colors": {},
    "btn_labels": {
        "send": "WYŚLIJ",
        "build": "🔨 Build",
        "audit": "🔍 Sprawdź",
        "github": "🐙 GitHub",
        "self_edit": "🧬 Self-Edycja",
        "settings": "🎨 Ustawienia"
    }
}

def load_config() -> dict:
    if not CONFIG_FILE.exists():
        save_config(DEFAULT_CONFIG)
        return DEFAULT_CONFIG.copy()
    try:
        data = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
        merged = {**DEFAULT_CONFIG, **data}
        merged["btn_labels"] = {**DEFAULT_CONFIG["btn_labels"], **data.get("btn_labels", {})}
        merged["btn_colors"] = {**DEFAULT_CONFIG["btn_colors"], **data.get("btn_colors", {})}
        return merged
    except Exception:
        return DEFAULT_CONFIG.copy()

def save_config(data: dict) -> dict:
    cur = load_config() if CONFIG_FILE.exists() else DEFAULT_CONFIG.copy()
    cur.update(data)
    CONFIG_FILE.write_text(json.dumps(cur, indent=2, ensure_ascii=False), encoding="utf-8")
    return cur
