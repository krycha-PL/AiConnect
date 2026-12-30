import json, subprocess, shutil
from pathlib import Path
import httpx
from config import WORKSPACES_DIR, VENV_PYTHON, load_config
import engine, notifications

current_game_proc = None

def generate_or_update_game(pid: str, prompt_text: str, model_name: str, mode: str = "python") -> str:
    cfg = load_config()
    pd = WORKSPACES_DIR / pid
    pd.mkdir(parents=True, exist_ok=True)
    url = engine.get_ollama_base()

    target_file = "game_live.py" if mode == "python" else "index.html"
    existing_code = (pd / target_file).read_text(encoding="utf-8") if (pd / target_file).exists() else ""

    if mode == "python":
        sys_inst = (
            "You are a game and animation developer. Create a complete, runnable, self-contained Python game or animation "
            "using standard `tkinter` (Canvas, 60 FPS using root.after(16, loop)) or `pygame` (if needed, prefer tkinter for zero-dependency smooth windowed games). "
            "Return ONLY valid JSON: {\"summary\": \"what was created/changed\", \"code\": \"full runnable python code\"}"
        )
    else:
        sys_inst = (
            "You are an HTML5 Canvas / WebGL game developer. Create a complete, single-file interactive minigame or animation "
            "with CSS and JS embedded inside one HTML file (great for desktop and mobile WhatsApp/Discord preview). "
            "Return ONLY valid JSON: {\"summary\": \"what was created/changed\", \"code\": \"full html code\"}"
        )

    user_msg = f"Existing code in {target_file}:\n{existing_code[:8000]}\n\nUser request / changes to apply: {prompt_text}"
    resp = httpx.Client(trust_env=False).post(
        url + "/api/chat",
        json={
            "model": model_name,
            "messages": [{"role": "system", "content": sys_inst}, {"role": "user", "content": user_msg}],
            "format": "json",
            "stream": False,
            "options": {"temperature": 0.4, "num_ctx": int(cfg.get("num_ctx", 16384))}
        },
        timeout=None
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Błąd Ollama ({resp.status_code}): {resp.text[:200]}")

    data = json.loads(resp.json().get("message", {}).get("content", "{}"))
    code = data.get("code", "").strip()
    summary = data.get("summary", "Zaktualizowano grę/animację.")
    if not code:
        raise RuntimeError("Model nie zwrócił kodu gry.")

    (pd / target_file).write_text(code, encoding="utf-8")
    engine.git_commit(pd, f"🎮 Game Studio ({target_file}): {prompt_text[:30]}")
    launch_game_preview(pid, mode)
    notifications.notify_all(f"🎮 Zaktualizowano grę w projekcie ({target_file}): {summary}", pd / target_file)
    return summary

def launch_game_preview(pid: str, mode: str = "python"):
    global current_game_proc
    pd = WORKSPACES_DIR / pid
    if current_game_proc and current_game_proc.poll() is None:
        try: current_game_proc.terminate()
        except Exception: pass

    if mode == "python" and (pd / "game_live.py").exists():
        current_game_proc = subprocess.Popen([VENV_PYTHON, "game_live.py"], cwd=str(pd))
    elif (pd / "index.html").exists():
        subprocess.Popen(["cmd", "/c", "start", "", str(pd / "index.html")], shell=True)

def export_game_executable(pid: str, mode: str = "python") -> str:
    pd = WORKSPACES_DIR / pid
    if mode == "python" and (pd / "game_live.py").exists():
        res = subprocess.run([VENV_PYTHON, "-m", "PyInstaller", "--noconsole", "--onefile", "--name", "MojaGra", "game_live.py"], cwd=str(pd), capture_output=True, text=True)
        exe = pd / "dist" / "MojaGra.exe"
        if exe.exists():
            shutil.copy2(exe, pd / "MojaGra.exe")
            return str(pd / "MojaGra.exe")
        raise RuntimeError(res.stderr[-300:])
    elif (pd / "index.html").exists():
        return str(pd / "index.html")
    raise RuntimeError("Brak wygenerowanej gry do eksportu.")
