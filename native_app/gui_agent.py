import time, base64, json, subprocess
from io import BytesIO
from pathlib import Path
from PIL import ImageGrab
import pyautogui
import httpx
from config import WORKSPACES_DIR, load_config

pyautogui.FAILSAFE = True
pyautogui.PAUSE = 0.35

def take_screen_b64(save_path: Path = None) -> str:
    img = ImageGrab.grab()
    if save_path:
        img.save(save_path)
    buf = BytesIO()
    img.resize((1280, 720)).save(buf, format="JPEG", quality=75)
    return base64.b64encode(buf.getvalue()).decode("utf-8")

def execute_gui_task(pid: str, app_exe: str, task_description: str, model_name: str, max_steps: int = 8) -> str:
    cfg = load_config()
    pd = WORKSPACES_DIR / pid
    url = cfg.get("ollama_url", "http://127.0.0.1:11434").strip().rstrip("/")
    if not url.startswith("http"):
        url = "http://" + url

    if app_exe and Path(app_exe).exists():
        subprocess.Popen([app_exe], cwd=str(Path(app_exe).parent))
        time.sleep(3.5)

    sw, sh = pyautogui.size()
    logs = []

    for step in range(1, max_steps + 1):
        shot_file = pd / f"gui_step_{step}_{int(time.time())}.jpg"
        b64_img = take_screen_b64(shot_file)
        prompt = (
            f"You are a desktop GUI automation agent. Screen resolution: {sw}x{sh}.\n"
            f"User goal: {task_description}\n"
            f"Step {step}/{max_steps}. Previous actions: {logs[-3:]}\n"
            "Analyze the screenshot and return ONLY valid JSON with ONE next action:\n"
            '{"thought": "what I see", "action": "click|double_click|type|hotkey|wait|done", '
            '"x": 500, "y": 300, "text": "text to type", "keys": ["ctrl", "s"]}'
        )
        resp = httpx.Client(trust_env=False).post(
            url + "/api/chat",
            json={
                "model": model_name,
                "messages": [{"role": "user", "content": prompt, "images": [b64_img]}],
                "format": "json",
                "stream": False,
                "options": {"temperature": 0.1}
            },
            timeout=None
        )
        if resp.status_code != 200:
            logs.append(f"Step {step}: Błąd API ({resp.status_code})")
            break

        try:
            act = json.loads(resp.json().get("message", {}).get("content", "{}"))
        except Exception:
            logs.append(f"Step {step}: Nieprawidłowy JSON z modelu")
            break

        kind = act.get("action", "done")
        thought = act.get("thought", "")
        x, y = int(act.get("x", sw // 2)), int(act.get("y", sh // 2))
        logs.append(f"Krok {step} [{kind}]: {thought}")

        if kind == "done":
            break
        elif kind == "click":
            pyautogui.click(x, y)
        elif kind == "double_click":
            pyautogui.doubleClick(x, y)
        elif kind == "type":
            pyautogui.click(x, y)
            pyautogui.write(str(act.get("text", "")), interval=0.03)
        elif kind == "hotkey":
            keys = act.get("keys", [])
            if keys:
                pyautogui.hotkey(*keys)
        elif kind == "wait":
            time.sleep(2.0)

        time.sleep(1.0)

    return "\n".join(logs)
