import power_and_hooks
import os, re, json, shutil, zipfile, subprocess, time
from pathlib import Path
import httpx
from duckduckgo_search import DDGS
import rag
from config import WORKSPACES_DIR, VENV_PYTHON, load_config

def get_ollama_base() -> str:
    url = load_config().get("ollama_url", "http://127.0.0.1:11434").strip().rstrip("/")
    return url if url.startswith("http") else "http://" + url

def fetch_models() -> tuple[bool, list[str]]:
    try:
        r = httpx.Client(trust_env=False).get(get_ollama_base() + "/api/tags", timeout=3.0)
        if r.status_code == 200:
            return True, sorted([m["name"] for m in r.json().get("models", [])])
    except Exception:
        pass
    return False, []

def search_web(q: str) -> str:
    try:
        res = DDGS(timeout=5).text(q, max_results=4)
        return "\n".join([f"- {r.get('title')}: {r.get('body')}" for r in res])
    except Exception as e:
        return f"Brak wynikow sieci: {e}"

def list_projects() -> list[dict]:
    projs = []
    for d in WORKSPACES_DIR.iterdir():
        if d.is_dir():
            mf = d / ".project_meta.json"
            if mf.exists():
                try:
                    projs.append(json.loads(mf.read_text(encoding="utf-8")))
                    continue
                except Exception:
                    pass
            projs.append({"id": d.name, "name": d.name, "history": []})
    return sorted(projs, key=lambda x: x["id"], reverse=True)

def create_project(name: str) -> dict:
    clean = name.strip() or "Nowy Projekt"
    pid = f"{int(time.time())}_{re.sub(r'[^a-zA-Z0-9_-]', '', clean)[:20]}"
    pd = WORKSPACES_DIR / pid
    pd.mkdir(parents=True, exist_ok=True)
    meta = {"id": pid, "name": clean, "history": []}
    (pd / ".project_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")
    return meta

def load_project(pid: str) -> dict:
    mf = WORKSPACES_DIR / pid / ".project_meta.json"
    return json.loads(mf.read_text(encoding="utf-8")) if mf.exists() else {"id": pid, "name": pid, "history": []}

def save_project(pid: str, meta: dict):
    pd = WORKSPACES_DIR / pid
    pd.mkdir(parents=True, exist_ok=True)
    (pd / ".project_meta.json").write_text(json.dumps(meta, ensure_ascii=False, indent=2), encoding="utf-8")

def git_commit(pd: Path, msg: str):
    subprocess.run(["git", "init"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "add", "."], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "commit", "-m", msg], cwd=str(pd), capture_output=True)

def get_git_history(pid: str) -> list[dict]:
    pd = WORKSPACES_DIR / pid
    if not (pd / ".git").exists():
        return []
    res = subprocess.run(["git", "log", "--pretty=format:%h|%ad|%s", "--date=short", "-n", "30"], cwd=str(pd), capture_output=True, text=True)
    return [{"hash": p[0], "date": p[1], "msg": p[2]} for l in res.stdout.splitlines() if len(p := l.split("|", 2)) == 3]

def restore_git_version(pid: str, commit_hash: str):
    pd = WORKSPACES_DIR / pid
    subprocess.run(["git", "checkout", commit_hash, "--", "."], cwd=str(pd), capture_output=True)
    git_commit(pd, f"Przywrocono wersje: {commit_hash}")

def export_git_zip(pid: str, commit_hash: str, out_path: str):
    subprocess.run(["git", "archive", "--format=zip", f"--output={out_path}", commit_hash], cwd=str(WORKSPACES_DIR / pid), capture_output=True)

def github_sync(pid: str, repo_url: str, token: str, action: str) -> str:
    pd = WORKSPACES_DIR / pid
    auth_url = f"https://{token.strip()}@{repo_url.strip().replace('https://', '')}"
    subprocess.run(["git", "init"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", auth_url], cwd=str(pd), capture_output=True)
    if action == "pull":
        res = subprocess.run(["git", "pull", "origin", "main"], cwd=str(pd), capture_output=True, text=True)
        if res.returncode != 0: res = subprocess.run(["git", "pull", "origin", "master"], cwd=str(pd), capture_output=True, text=True)
        if res.returncode != 0: raise RuntimeError(res.stderr[:250])
        return "Pobrano z GitHub!"
    git_commit(pd, "Sync AI Studio")
    subprocess.run(["git", "branch", "-M", "main"], cwd=str(pd), capture_output=True)
    res = subprocess.run(["git", "push", "-u", "origin", "main", "--force"], cwd=str(pd), capture_output=True, text=True)
    if res.returncode != 0: raise RuntimeError(res.stderr[:250])
    return "Wyslano na GitHub!"

def build_project(pid: str) -> str:
    pd = WORKSPACES_DIR / pid
    if (pd / "pom.xml").exists():
        res = subprocess.run(["mvn", "clean", "package"], cwd=str(pd), capture_output=True, text=True, shell=True)
        jars = list((pd / "target").glob("*.jar")) if (pd / "target").exists() else []
        if jars: shutil.copy2(jars[0], pd / jars[0].name); return jars[0].name
        raise RuntimeError(res.stderr[-400:] or res.stdout[-400:])
    py_files = list(pd.glob("*.py"))
    if py_files:
        res = subprocess.run([VENV_PYTHON, "-m", "PyInstaller", "--onefile", py_files[0].name], cwd=str(pd), capture_output=True, text=True)
        exes = list((pd / "dist").glob("*.exe")) if (pd / "dist").exists() else []
        if exes: shutil.copy2(exes[0], pd / exes[0].name); return exes[0].name
        raise RuntimeError(res.stderr[-400:])
    raise RuntimeError("Brak pom.xml lub .py do kompilacji.")

def parse_and_save_files(pd: Path, reply: str) -> tuple[str, list[str]]:
    gf = []
    pat = r"(?:<<<|>>>)FILE:(.*?)(?:>>>|<<<)\s*(.*?)\s*(?:<<<|>>>)END_FILE(?:>>>|<<<)"
    found = re.findall(pat, reply, re.DOTALL)
    if not found: found.extend(re.findall(r'<file\s+path=["\'](.*?)["\']>\s*(.*?)\s*</file>', reply, re.DOTALL))
    if not found:
        blocks = reply.split("```")
        for i in range(1, len(blocks), 2):
            hdr = blocks[i - 1].strip().splitlines()
            m_name = re.search(r"([a-zA-Z0-9_./-]+\.[a-zA-Z0-9]{1,8})", hdr[-1] if hdr else "")
            lines = blocks[i].splitlines()
            body = "\n".join(lines[1:]) if len(lines) > 1 else ""
            if m_name and body.strip() and (lines[0].strip().lower() if lines else "") != "python-run":
                found.append((m_name.group(1), body))
    for fn, cnt in found:
        rel = Path(fn.strip().lstrip("/\\"))
        tf = (pd / rel).resolve()
        if str(tf).startswith(str(pd.resolve())):
            tf.parent.mkdir(parents=True, exist_ok=True)
            tf.write_text(cnt, encoding="utf-8")
            gf.append(rel.name if len(rel.parts) == 1 else str(rel).replace("\\", "/"))
    py_pat = r"(?:(?:<<<|>>>)RUN_PYTHON(?:>>>|<<<)?\s*(.*?)\s*(?:<<<|>>>)(?:END_PYTHON)?(?:>>>|<<<)|<run_python>\s*(.*?)\s*</run_python>|```python-run\s*(.*?)\s*```)"
    for m_py in re.findall(py_pat, reply, re.DOTALL):
        py_code = next((x for x in m_py if x and x.strip()), "")
        if not py_code: continue
        before = set(p.name for p in pd.iterdir() if p.is_file())
        live_out = ""
        try:
            res = subprocess.run([VENV_PYTHON, "-c", py_code], cwd=str(pd), timeout=60, capture_output=True, text=True)
            live_out = (res.stdout + "\n" + res.stderr).strip()
            if "subprocess" in py_code or "os.startfile" in py_code or ".exe" in py_code.lower():
                time.sleep(2.5)
                try:
                    from PIL import ImageGrab
                    shot_name = f"live_test_{int(time.time())}.png"
                    ImageGrab.grab().save(pd / shot_name)
                    gf.append(shot_name)
                except Exception:
                    pass
        except Exception as e:
            live_out = str(e)
        gf.extend(list(set(p.name for p in pd.iterdir() if p.is_file()) - before))
        if live_out:
            reply += f"\n\n📺 [LIVE TEST LOG]:\n{live_out[:1200]}"
    if len(gf) > 1 or any("/" in x for x in gf):
        pack = f"paczka_{int(time.time())}.zip"
        with zipfile.ZipFile(pd / pack, "w") as zf:
            for item in pd.rglob("*"):
                if item.is_file() and item.name != ".project_meta.json" and not item.name.endswith(".zip"):
                    zf.write(item, arcname=item.relative_to(pd))
        gf.append(pack)
    cr = re.sub(pat, lambda m: f"\n📎 Utworzono: {m.group(1).strip()}\n", reply, flags=re.DOTALL)
    cr = re.sub(r'<file\s+path=["\'](.*?)["\']>\s*(.*?)\s*</file>', lambda m: f"\n📎 Utworzono: {m.group(1).strip()}\n", cr, flags=re.DOTALL)
    cr = re.sub(py_pat, "\n⚙️ Wykonano generator plików.\n", cr, flags=re.DOTALL)
    return cr, list(dict.fromkeys(gf))

def send_chat_message(pid: str, message: str, model_name: str, lang: str, use_internet: bool) -> dict:
    cfg = load_config()
    pd = WORKSPACES_DIR / pid
    meta = load_project(pid)
    h = meta["history"]
    h.append({"role": "user", "content": message})
    save_project(pid, meta)
    ctx = "".join([f"\n--- PLIK ({f.name}) ---\n{f.read_text(encoding='utf-8', errors='ignore')[:4000]}\n" for f in pd.iterdir() if f.is_file() and f.name != ".project_meta.json" and f.suffix.lower() in [".txt",".py",".js",".json",".yml",".xml",".java",".md",".html"]])
    lmap = {"pl": "Odpowiadaj po polsku.", "en": "Respond in British English.", "us": "Respond in American English.", "de": "Antworte auf Deutsch.", "es": "Responde en espanol."}
    allowed_apps = cfg.get("allowed_apps", [])
    apps_inst = ""
    if allowed_apps:
        apps_inst = "\nMasz dostep do ponizszych lokalnych aplikacji na komputerze uzytkownika (mozesz je uruchamiac i testowac za pomoca subprocess w <<<RUN_PYTHON>>>):\n" + "\n".join([f"- {a}" for a in allowed_apps]) + "\n"
    si = (
        f"{lmap.get(lang, '')}\n{cfg.get('custom_system_prompt', '')}{apps_inst}\n"
        "ALWAYS respond in valid JSON with this exact schema:\n"
        '{"message": "your text reply to user", "files": [{"path": "folder/file.ext", "content": "exact file content"}], "run_python": "optional python script to generate binary files like PNG/MP3/PDF/STL"}\n'
        "Put every generated code or text file inside the 'files' array as a separate object so no characters get broken."
        + ctx
    ).strip()
    if use_internet: si += "\n[INTERNET]:\n" + search_web(message)
    msgs = [{"role": "system", "content": si}]
    for m in h:
        if not m.get("content"): continue
        if msgs[-1]["role"] == m["role"]: msgs[-1]["content"] += "\n" + m["content"]
        else: msgs.append({"role": m["role"], "content": m["content"]})
    resp = httpx.Client(trust_env=False).post(get_ollama_base() + "/api/chat", json={"model": model_name, "messages": msgs, "format": "json", "stream": False, "options": {"temperature": float(cfg.get("temperature", 0.7)), "num_ctx": int(cfg.get("num_ctx", 16384))}}, timeout=None)
    if resp.status_code != 200: raise RuntimeError(f"Blad Ollama ({resp.status_code}): {resp.text[:250]}")
    raw_content = resp.json().get("message", {}).get("content", "")
    try:
        jdata = json.loads(raw_content)
        cr = jdata.get("message", "")
        gf = []
        for fobj in jdata.get("files", []):
            fn, cnt = fobj.get("path", "").strip(), fobj.get("content", "")
            if fn:
                rel = Path(fn.lstrip("/\\"))
                tf = (pd / rel).resolve()
                if str(tf).startswith(str(pd.resolve())):
                    tf.parent.mkdir(parents=True, exist_ok=True)
                    tf.write_text(cnt, encoding="utf-8")
                    gf.append(str(rel).replace("\\", "/"))
        py_code = jdata.get("run_python", "").strip()
        if py_code:
            before = set(p.name for p in pd.iterdir() if p.is_file())
            res_p = subprocess.run([VENV_PYTHON, "-c", py_code], cwd=str(pd), timeout=60, capture_output=True, text=True)
            gf.extend(list(set(p.name for p in pd.iterdir() if p.is_file()) - before))
            if (res_p.stdout + res_p.stderr).strip():
                cr += f"\n\n📺 [LOG]:\n{(res_p.stdout + res_p.stderr).strip()[:1000]}"
        if len(gf) > 1 or any("/" in x for x in gf):
            pack = f"paczka_{int(time.time())}.zip"
            with zipfile.ZipFile(pd / pack, "w") as zf:
                for item in pd.rglob("*"):
                    if item.is_file() and item.name != ".project_meta.json" and not item.name.endswith(".zip"):
                        zf.write(item, arcname=item.relative_to(pd))
            gf.append(pack)
    except Exception:
        cr, gf = parse_and_save_files(pd, raw_content)
    if gf: git_commit(pd, f"AI: {', '.join(gf)}")
    h.append({"role": "assistant", "content": cr, "files": gf})
    save_project(pid, meta)
    power_and_hooks.reset_idle_timer()
    return meta

def run_code_audit(pid: str, level: int, model_name: str, target_file: str, original_prompt: str) -> tuple[str, list[str]]:
    cfg = load_config()
    pd = WORKSPACES_DIR / pid
    files = [pd / target_file] if (target_file and (pd / target_file).is_file()) else [i for i in pd.rglob("*") if i.is_file() and ".git" not in i.parts and i.name != ".project_meta.json" and i.suffix.lower() in [".py",".js",".java",".xml",".yml",".json",".html",".css",".cpp",".cs",".ts"]]
    if not files: raise RuntimeError("Brak plikow z kodem do audytu.")
    bundle = "".join([f"\n<<<FILE:{str(f.relative_to(pd)).replace(chr(92),'/')}>>>\n{f.read_text(encoding='utf-8', errors='ignore')[:5000]}\n<<<END_FILE>>>\n" for f in files[:8]])
    lmap = {1: "POZIOM 1: Sprawdz bledne komendy, skladnie i biblioteki. Popraw.", 2: "POZIOM 2: Sprawdz komendy w calych wyrazeniach i logice. Popraw.", 3: f"POZIOM 3: Sprawdz skladnie, dzialanie i zgodnosc z promptem: '{original_prompt}'. Popraw."}
    resp = httpx.Client(trust_env=False).post(get_ollama_base() + "/api/chat", json={"model": model_name, "messages": [{"role": "system", "content": "Niezalezny audytor kodu. Wypisz bledy i zwroc poprawione pliki w <<<FILE:sciezka>>>\ntresc\n<<<END_FILE>>>"}, {"role": "user", "content": f"{lmap.get(level, lmap[1])}\n{bundle}"}], "format": "json", "stream": False, "options": {"temperature": 0.2, "num_ctx": int(cfg.get("num_ctx", 16384))}}, timeout=None)
    cr, updated = parse_and_save_files(pd, resp.json().get("message", {}).get("content", ""))
    updated = [u for u in updated if not u.endswith(".zip")]
    if updated: git_commit(pd, f"✅ Audyt AI (P{level}): {', '.join(updated)}")
    return cr, updated

def pull_ollama_model(model_name: str):
    r = httpx.Client(trust_env=False).post(get_ollama_base() + "/api/pull", json={"name": model_name.strip(), "stream": False}, timeout=None)
    if r.status_code != 200:
        raise RuntimeError(f"Blad pobierania modelu: {r.text[:250]}")

def delete_ollama_model(model_name: str):
    r = httpx.Client(trust_env=False).request("DELETE", get_ollama_base() + "/api/delete", json={"name": model_name.strip()}, timeout=15.0)
    if r.status_code != 200:
        raise RuntimeError(f"Blad usuwania modelu: {r.text[:250]}")

def import_folder_as_repo(pid: str, src_folder: str):
    pd = WORKSPACES_DIR / pid
    src = Path(src_folder)
    for item in src.rglob("*"):
        if ".git" in item.parts:
            continue
        rel = item.relative_to(src)
        dest = pd / rel
        if item.is_dir():
            dest.mkdir(parents=True, exist_ok=True)
        elif item.is_file():
            dest.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(item, dest)
    git_commit(pd, f"Zaimportowano repozytorium z folderu: {src.name}")

def ai_self_edit_code(file_name: str, instruction: str, model_name: str) -> str:
    native_dir = Path(r"C:\AI_System\native_app")
    target = native_dir / file_name
    if not target.exists():
        raise RuntimeError("Nie znaleziono pliku aplikacji.")
    git_commit(native_dir, f"Backup przed Self-Edycja ({file_name})")
    current_code = target.read_text(encoding="utf-8")
    cfg = load_config()
    prompt = (
        f"Jestes inzynierem rozwijajacym te natywna aplikacje desktopowa (CustomTkinter + Python). "
        f"Oto aktualny kod pliku {file_name}:\n```python\n{current_code}\n```\n\n"
        f"Zadanie modyfikacji: {instruction}\n"
        f"Zwroc CALY, kompletny i dzialajacy zaktualizowany kod pliku {file_name} wewnatrz znacznikow:\n"
        f"<<<FILE:{file_name}>>>\ncaly zaktualizowany kod\n<<<END_FILE>>>"
    )
    resp = httpx.Client(trust_env=False).post(
        get_ollama_base() + "/api/chat",
        json={
            "model": model_name,
            "messages": [{"role": "user", "content": prompt}],
            "stream": False,
            "options": {"temperature": 0.2, "num_ctx": int(cfg.get("num_ctx", 16384))}
        },
        timeout=None
    )
    if resp.status_code != 200:
        raise RuntimeError(f"Blad Ollama: {resp.text[:250]}")
    reply = resp.json().get("message", {}).get("content", "")
    m = re.search(r"(?:<<<|>>>)FILE:.*?(?:>>>|<<<)\s*(.*?)\s*(?:<<<|>>>)END_FILE(?:>>>|<<<)", reply, re.DOTALL)
    if not m:
        raise RuntimeError("AI nie zwrocilo poprawnego bloku kodu. Sprobuj ponownie lub uzyj wiekszego modelu.")
    new_code = m.group(1)
    target.write_text(new_code, encoding="utf-8")
    git_commit(native_dir, f"🧬 AI Self-Edycja ({file_name}): {instruction[:40]}")
    return new_code


def build_project_with_autofix(pid: str, model_name: str, max_retries: int = 2) -> str:
    for attempt in range(max_retries + 1):
        try:
            return build_project(pid)
        except Exception as err:
            if attempt == max_retries or not model_name or model_name == "Brak połączenia":
                raise RuntimeError(f"Build nie powiódł się po {attempt + 1} próbach:\n{err}")
            pd = WORKSPACES_DIR / pid
            files = [f for f in pd.rglob("*") if f.is_file() and ".git" not in f.parts and f.suffix.lower() in [".java", ".py", ".xml"]]
            bundle = "".join([f"\n<<<FILE:{str(f.relative_to(pd)).replace(chr(92),'/')}>>>\n{f.read_text(encoding='utf-8', errors='ignore')[:4000]}\n<<<END_FILE>>>\n" for f in files[:6]])
            prompt = f"Kompilacja zwróciła błąd:\n{err}\n\nNapraw kod w plikach projektu i zwróć poprawione pliki w formacie <<<FILE:sciezka>>>\nkod\n<<<END_FILE>>>:\n{bundle}"
            resp = httpx.Client(trust_env=False).post(get_ollama_base() + "/api/chat", json={"model": model_name, "messages": [{"role": "user", "content": prompt}], "stream": False, "options": {"temperature": 0.2}}, timeout=None)
            cr, updated = parse_and_save_files(pd, resp.json().get("message", {}).get("content", ""))
            if updated:
                git_commit(pd, f"🔧 Auto-Fix Build (próba {attempt + 1}): {', '.join(updated)}")
