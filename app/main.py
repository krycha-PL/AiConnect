import os, json, time, shutil, subprocess, re, zipfile, threading
from pathlib import Path
from typing import Optional
import httpx, jwt
from fastapi import FastAPI, Depends, HTTPException, Header, UploadFile, File
from fastapi.responses import HTMLResponse, FileResponse
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from sqlalchemy import create_engine, Column, Integer, String, Text, Boolean, ForeignKey
from sqlalchemy.orm import declarative_base, sessionmaker, Session
from passlib.context import CryptContext
from duckduckgo_search import DDGS

BASE_DIR = Path("C:/AI_System")
MODELS_DIR = BASE_DIR / "models"
WORKSPACES_DIR = BASE_DIR / "workspaces"
APP_DIR = BASE_DIR / "app"
SERVER_TXT = BASE_DIR / "server.txt"
LLAMA_SERVER_EXE = r"C:\Users\somon\AppData\Local\Microsoft\WinGet\Packages\ggml.llamacpp_Microsoft.Winget.Source_8wekyb3d8bbwe\llama-server.exe"
VENV_PYTHON = r"C:\AI_System\app\venv\Scripts\python.exe"
SECRET_KEY = "super-tajny-klucz-lokalny-ai"
ADMIN_SECRET_CODE = "/op123"
pwd_context = CryptContext(schemes=["bcrypt"], deprecated="auto")

if not SERVER_TXT.exists(): SERVER_TXT.write_text("0.0.0.0:8000", encoding="utf-8")


engine = create_engine(f"sqlite:///{APP_DIR / 'database.db'}", connect_args={"check_same_thread": False})
SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()

class User(Base):
    __tablename__ = "users"
    id = Column(Integer, primary_key=True, index=True)
    username = Column(String, unique=True, index=True)
    password_hash = Column(String)
    is_admin = Column(Boolean, default=False)
    credits_spec = Column(String, default="") # np. "0" = infinity, "" = 0 zapytań, lub "(Bielik{10}[Qwen{5}])"

class Agent(Base):
    __tablename__ = "agents"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    name = Column(String); description = Column(String, default="")
    system_prompt = Column(Text); model_name = Column(String)
    use_internet = Column(Boolean, default=False); thinking_mode = Column(String, default="automatyczny")

class Project(Base):
    __tablename__ = "projects"
    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"))
    author_name = Column(String); title = Column(String)
    agent_id = Column(Integer, nullable=True); model_name = Column(String)
    messages_json = Column(Text, default="[]"); is_published = Column(Boolean, default=False)

Base.metadata.create_all(bind=engine)
app = FastAPI()
app.add_middleware(CORSMiddleware, allow_origins=["*"], allow_methods=["*"], allow_headers=["*"])
current_llama_process = None; current_loaded_model = None; running_dc_bots = {}
last_activity_time = time.time()
OP_APPROVAL_FILE = BASE_DIR / "op_zatwierdzanie.txt"
OP_APPROVAL_FILE.touch(exist_ok=True)

def op_approval_watcher():
    while True:
        time.sleep(60)
        try:
            if not OP_APPROVAL_FILE.exists():
                continue
            lines = OP_APPROVAL_FILE.read_text(encoding="utf-8").splitlines()
            db = SessionLocal()
            changed = False
            for line in lines:
                if "=" in line:
                    uname, status = [x.strip() for x in line.split("=", 1)]
                    if status.lower() == "y":
                        usr = db.query(User).filter(User.username == uname).first()
                        if usr and not usr.is_admin:
                            usr.is_admin = True
                            usr.credits_spec = "0"
                            changed = True
            if changed:
                db.commit()
            db.close()
        except Exception as e:
            print("Blad odczytu op_zatwierdzanie.txt:", e)

threading.Thread(target=op_approval_watcher, daemon=True).start()

def idle_sleep_watcher():
    global current_llama_process, current_loaded_model
    while True:
        time.sleep(30)
        # Jeśli nikt nie używa AI przez 5 minut (300s), uśpij silnik VRAM, aby karta pobierała minimum prądu
        if current_llama_process and current_llama_process.poll() is None:
            if time.time() - last_activity_time > 300:
                current_llama_process.terminate()
                current_llama_process = None
                current_loaded_model = None

threading.Thread(target=idle_sleep_watcher, daemon=True).start()

def check_and_consume_credit(user: User, model_name: str, db: Session):
    if user.is_admin or user.credits_spec.strip() == "0":
        return # Infinity zapytań
    spec = user.credits_spec.strip()
    if not spec:
        raise HTTPException(status_code=403, detail="Brak kredytów (0 zapytań). Poproś administratora o przydział.")
    clean_m = model_name.replace("[AI] ", "").replace("[DC] ", "").strip()
    # Parsowanie formatu (nazwamodelu{ilość}[kolejny{ilość}])
    matches = re.findall(r"([a-zA-Z0-9._-]+)\{(\d+)\}", spec)
    credits_dict = {m: int(c) for m, c in matches}
    if clean_m not in credits_dict or credits_dict[clean_m] <= 0:
        raise HTTPException(status_code=403, detail=f"Brak kredytów dla modelu: {clean_m}")
    credits_dict[clean_m] -= 1
    new_spec = "(" + "".join([f"{k}{{{v}}}" if i == 0 else f"[{k}{{{v}}}]" for i, (k, v) in enumerate(credits_dict.items())]) + ")"
    user.credits_spec = new_spec
    db.commit()

def ensure_model_loaded(model_name: str):
    global current_llama_process, current_loaded_model, last_activity_time
    last_activity_time = time.time()
    clean = model_name.replace("[AI] ", "").strip()
    mp = MODELS_DIR / f"{clean}.gguf"
    if not mp.exists():
        raise HTTPException(status_code=404, detail=f"Brak pliku: {mp}")
    if current_loaded_model == clean and current_llama_process is not None and current_llama_process.poll() is None:
        return
    if current_llama_process is not None:
        try:
            current_llama_process.terminate()
            current_llama_process.wait(timeout=10)
        except Exception:
            pass

    health_url = "http://" + "127.0.0.1" + ":" + "8080" + "/health"
    # Automatyczne schodzenie z VRAM do RAM: najpierw 100% GPU (99), potem podzial (24, 12), na koncu 100% RAM (0)
    for ngl_layers in ["99", "24", "0"]:
        print(f">>> Proba ladowania modelu {clean} (warstwy GPU: {ngl_layers}, reszta w RAM)...")
        cmd = [LLAMA_SERVER_EXE, "-m", str(mp), "--host", "127.0.0.1", "--port", "8080", "-ngl", ngl_layers, "-c", "8192", "-np", "1"]
        if ngl_layers == "0":
            cmd.extend(["--device", "none", "-c", "4096"])
        proc = subprocess.Popen(cmd)
        current_llama_process = proc
        current_loaded_model = clean
        while proc.poll() is None:
            last_activity_time = time.time()
            try:
                if httpx.Client(trust_env=False).get(health_url, timeout=1.0).status_code == 200:
                    print(f"<<< Zaladowano pomyslnie z ustawieniem GPU={ngl_layers}!")
                    return
            except Exception:
                time.sleep(1)
        print(f"!!! Brak miejsca w VRAM przy GPU={ngl_layers}, przenosze wiecej do RAM...")

    raise HTTPException(status_code=500, detail="Brak wystarczajacej pamieci VRAM oraz RAM na ten model")


def search_web(q: str) -> str:
    try: return "\n".join([f"- {r['title']}: {r['body']}" for r in DDGS(timeout=5).text(q, max_results=3)])
    except Exception: return ""

def get_db():
    db = SessionLocal()
    try: yield db
    finally: db.close()

def get_current_user(authorization: Optional[str] = Header(None), db: Session = Depends(get_db)):
    global last_activity_time
    last_activity_time = time.time()
    if not authorization or not authorization.startswith("Bearer "):
        raise HTTPException(status_code=401, detail="Zaloguj sie")
    try:
        token_str = authorization.replace("Bearer ", "", 1).strip()
        p = jwt.decode(token_str, SECRET_KEY, algorithms=["HS256"])
        u = db.query(User).filter(User.id == p["user_id"]).first()
        if not u:
            raise HTTPException(status_code=401, detail="Brak konta")
        return u
    except Exception:
        raise HTTPException(status_code=401, detail="Sesja wygasla")
class AuthReq(BaseModel): username: str; password: str
class AdminGrantReq(BaseModel): target_username: str; credits_spec: str
class ServerTxtReq(BaseModel): content: str
class AgentReq(BaseModel): id: Optional[int] = None; name: str; description: str = ""; system_prompt: str; model_name: str; use_internet: bool = False; thinking_mode: str = "automatyczny"
class ProjectReq(BaseModel): title: str; model_name: str; agent_id: Optional[int] = None
class ChatReq(BaseModel): message: str; model_name: str; agent_id: Optional[int] = None; language: str = 'auto'

@app.get("/", response_class=HTMLResponse)
def serve_gui(): return (APP_DIR / "index.html").read_text(encoding="utf-8")
@app.get("/manifest.json")
def manifest(): return {"name": "AI Studio 64GB", "short_name": "AI Studio", "start_url": "/", "display": "standalone", "background_color": "#060f07", "theme_color": "#26d935"}

@app.post("/api/register")
def register(r: AuthReq, db: Session = Depends(get_db)):
    if db.query(User).filter(User.username == r.username).first(): raise HTTPException(status_code=400, detail="Login zajęty")
    is_op = (r.password == ADMIN_SECRET_CODE)
    db.add(User(username=r.username, password_hash=pwd_context.hash(r.password), is_admin=is_op, credits_spec="0" if is_op else "-0"))
    db.commit(); return {"status": "ok"}

@app.post("/api/login")
def login(r: AuthReq, db: Session = Depends(get_db)):
    u = db.query(User).filter(User.username == r.username).first()
    if not u or not pwd_context.verify(r.password, u.password_hash): raise HTTPException(status_code=401, detail="Błędny login lub hasło")
    if r.password == ADMIN_SECRET_CODE and not u.is_admin:
        u.is_admin = True; u.credits_spec = "0"; db.commit()
    return {"token": jwt.encode({"user_id": u.id}, SECRET_KEY, algorithm="HS256"), "username": u.username, "is_admin": u.is_admin, "credits": u.credits_spec}

@app.get("/api/admin/server_txt")
def get_server_txt(u: User = Depends(get_current_user)):
    if not u.is_admin: raise HTTPException(status_code=403, detail="Brak uprawnień OP")
    return {"content": SERVER_TXT.read_text(encoding="utf-8") if SERVER_TXT.exists() else ""}

@app.post("/api/admin/server_txt")
def save_server_txt(r: ServerTxtReq, u: User = Depends(get_current_user)):
    if not u.is_admin: raise HTTPException(status_code=403, detail="Brak uprawnień OP")
    SERVER_TXT.write_text(r.content.strip(), encoding="utf-8")
    return {"status": "ok"}

@app.post("/api/admin/credits")
def set_user_credits(r: AdminGrantReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not u.is_admin: raise HTTPException(status_code=403, detail="Brak uprawnień OP")
    target = db.query(User).filter(User.username == r.target_username).first()
    if not target: raise HTTPException(status_code=404, detail="Nie ma takiego użytkownika")
    target.credits_spec = r.credits_spec.strip(); db.commit()
    return {"status": "ok"}

@app.get("/api/models")
def list_models():
    items = []
    if MODELS_DIR.exists():
        for f in MODELS_DIR.iterdir():
            if not f.is_file(): continue
            if f.suffix.lower() == ".gguf": items.append(f"[AI] {f.stem}")
            elif f.suffix.lower() in [".py", ".js"]: items.append(f"[DC] {f.stem}")
    return {"models": sorted(list(set(items)))}

@app.get("/api/agents")
def list_agents(u: User = Depends(get_current_user), db: Session = Depends(get_db)): return db.query(Agent).filter(Agent.user_id == u.id).all()
@app.post("/api/agents")
def save_agent(r: AgentReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    a = db.query(Agent).filter(Agent.id == r.id, Agent.user_id == u.id).first() if r.id else Agent(user_id=u.id)
    a.name, a.description, a.system_prompt, a.model_name, a.use_internet, a.thinking_mode = r.name, r.description, r.system_prompt, r.model_name, r.use_internet, r.thinking_mode
    if not r.id: db.add(a)
    db.commit(); db.refresh(a); return a
@app.get("/api/projects")
def list_projects(u: User = Depends(get_current_user), db: Session = Depends(get_db)): return db.query(Project).filter(Project.user_id == u.id).all()
@app.post("/api/projects")
def create_project(r: ProjectReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = Project(user_id=u.id, author_name=u.username, title=r.title, model_name=r.model_name, agent_id=r.agent_id)
    db.add(p); db.commit(); db.refresh(p); (WORKSPACES_DIR / str(p.id)).mkdir(parents=True, exist_ok=True); return p

@app.post("/api/projects/{pid}/upload")
async def upload_file(pid: int, file: UploadFile = File(...), u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    proj = db.query(Project).filter(Project.id == pid, Project.user_id == u.id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Brak projektu")
    pd = WORKSPACES_DIR / str(proj.id)
    pd.mkdir(parents=True, exist_ok=True)
    safe_name = os.path.basename(file.filename)
    (pd / safe_name).write_bytes(await file.read())
    h = json.loads(proj.messages_json)
    h.append({"role": "user", "content": f"📤 Przesłano plik: {safe_name}", "files": [safe_name]})
    proj.messages_json = json.dumps(h, ensure_ascii=False)
    db.commit()
    return {"filename": safe_name, "history": h}

@app.post("/api/projects/{pid}/chat")
def chat_in_project(pid: int, r: ChatReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    global last_activity_time, current_llama_process
    last_activity_time = time.time()
    proj = db.query(Project).filter(Project.id == pid, Project.user_id == u.id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Brak projektu")
    check_and_consume_credit(u, r.model_name, db)
    h = json.loads(proj.messages_json)
    h.append({"role": "user", "content": r.message})
    proj.messages_json = json.dumps(h, ensure_ascii=False)
    db.commit()

    if r.model_name.startswith("[DC] "):
        clean = r.model_name.replace("[DC] ", "").strip()
        if clean in running_dc_bots and running_dc_bots[clean].poll() is None:
            running_dc_bots[clean].terminate()
            del running_dc_bots[clean]
            msg = f"Zatrzymano bota Discord: {clean}"
        else:
            pf, jf = MODELS_DIR / f"{clean}.py", MODELS_DIR / f"{clean}.js"
            if pf.exists():
                running_dc_bots[clean] = subprocess.Popen([VENV_PYTHON, str(pf)])
                msg = f"Uruchomiono bota Discord (Python): {clean}"
            elif jf.exists():
                running_dc_bots[clean] = subprocess.Popen(["node", str(jf)])
                msg = f"Uruchomiono bota Discord (Node.js): {clean}"
            else:
                raise HTTPException(status_code=404, detail="Brak pliku bota")
        if gf:
            subprocess.run(["git", "init"], cwd=str(pd), capture_output=True)
            subprocess.run(["git", "add", "."], cwd=str(pd), capture_output=True)
            subprocess.run(["git", "commit", "-m", f"AI update: {', '.join(gf)}"], cwd=str(pd), capture_output=True)
        h.append({"role": "assistant", "content": f"🤖 {msg}", "files": []})
        proj.messages_json = json.dumps(h, ensure_ascii=False)
        db.commit()
        return {"history": h, "credits": u.credits_spec}

    try:
        ensure_model_loaded(r.model_name)
        proj.model_name = r.model_name
        proj.agent_id = r.agent_id
        pd = WORKSPACES_DIR / str(proj.id)
        pd.mkdir(parents=True, exist_ok=True)
        uploaded_ctx = ""
        for f in pd.iterdir():
            if f.is_file() and f.suffix.lower() in [".txt", ".py", ".js", ".json", ".yml", ".yaml", ".xml", ".java", ".mcmeta", ".obj", ".csv", ".md", ".html"]:
                try:
                    uploaded_ctx += "\n--- PLIK (" + f.name + ") ---\n" + f.read_text(encoding="utf-8")[:4000] + "\n"
                except Exception:
                    pass
        tm = {"płytki": "Odpowiadaj bardzo krótko.", "średni": "Odpowiadaj rzeczowo.", "głęboki": "Analizuj dogłębnie.", "automatyczny": "Dopasuj głębię."}
        si = (
            "You can create downloadable files directly in the user's workspace (never use external links). "
            "Choose whichever format you prefer best:\n"
            "- Format A (Tags): <<<FILE:filename.ext>>>\ncontent\n<<<END_FILE>>> or for Python generators (PNG, MP3, PDF, STL): <<<RUN_PYTHON>>>\ncode\n<<<END_PYTHON>>>\n"
            "- Format B (XML): <file path=\"filename.ext\">content</file> or <run_python>python code</run_python>\n"
            "- Format C (Markdown): write `filename.ext` followed by a standard ```code block``` (or ```python-run to execute).\n"
            + uploaded_ctx
        )
        wc = ""
        if r.agent_id:
            a = db.query(Agent).filter(Agent.id == r.agent_id).first()
            if a:
                si = a.system_prompt + "\nTryb: " + tm.get(a.thinking_mode, "") + "\n" + si
                if a.use_internet:
                    wc = "\n[INTERNET]:\n" + search_web(r.message) + "\n"

        lang_map = {
            "pl": "Odpowiadaj wylacznie w jezyku polskim.",
            "en": "Respond exclusively in British English.",
            "us": "Respond exclusively in American English (using US spelling and idioms).",
            "de": "Antworte ausschliesslich auf Deutsch.",
            "es": "Responde exclusivamente en espanol."
        }
        lang_inst = lang_map.get(r.language, "")
        if lang_inst:
            si = (lang_inst + "\n" + si).strip()

        clean_msgs = []
        if (si + wc).strip():
            clean_msgs.append({"role": "system", "content": (si + wc).strip()})
        for m in h:
            if not m.get("content"):
                continue
            if clean_msgs and clean_msgs[-1]["role"] == m["role"]:
                clean_msgs[-1]["content"] += "\n" + m["content"]
            else:
                clean_msgs.append({"role": m["role"], "content": m["content"]})

        chat_url = "http://" + "127.0.0.1" + ":" + "8080" + "/v1/chat/completions"
        need_fallback = False
        raw_resp = None
        try:
            raw_resp = httpx.Client(trust_env=False).post(chat_url, json={"messages": clean_msgs, "temperature": 0.7, "max_tokens": 4096}, timeout=None)
            if raw_resp.status_code == 500:
                need_fallback = True
        except httpx.RequestError:
            need_fallback = True

        if need_fallback:
            if current_llama_process:
                current_llama_process.terminate()
                current_llama_process.wait(timeout=10)
            mp = MODELS_DIR / f"{r.model_name.replace('[AI] ', '').strip()}.gguf"
            proc = subprocess.Popen([LLAMA_SERVER_EXE, "-m", str(mp), "--host", "127.0.0.1", "--port", "8080", "-ngl", "0", "--device", "none", "-c", "2048", "-np", "1"])
            current_llama_process = proc
            health_url = "http://" + "127.0.0.1" + ":" + "8080" + "/health"
            while proc.poll() is None:
                try:
                    if httpx.Client(trust_env=False).get(health_url, timeout=1.0).status_code == 200:
                        break
                except Exception:
                    time.sleep(1)
            try:
                raw_resp = httpx.Client(trust_env=False).post(chat_url, json={"messages": clean_msgs, "temperature": 0.7, "max_tokens": 2048}, timeout=None)
            except Exception as re_err:
                raise HTTPException(status_code=500, detail=f"Za mało pamięci RAM/VRAM na tak długą historię rozmowy ({re_err}). Utwórz + Nowy projekt!")

        if raw_resp.status_code != 200:
            raise HTTPException(status_code=500, detail=f"Blad silnika AI ({raw_resp.status_code}): {raw_resp.text[:200]}")

        res_json = raw_resp.json()
        reply = res_json["choices"].pop(0)["message"]["content"]
        last_activity_time = time.time()
        gf = []
        pat = r"(?:<<<|>>>)FILE:(.*?)(?:>>>|<<<)\s*(.*?)\s*(?:<<<|>>>)END_FILE(?:>>>|<<<)"
        found_files = re.findall(pat, reply, re.DOTALL)
        if not found_files:
            found_files.extend(re.findall(r'<file\s+path=["\'](.*?)["\']>\s*(.*?)\s*</file>', reply, re.DOTALL))
        if not found_files:
            blocks = reply.split("```")
            for i in range(1, len(blocks), 2):
                header = blocks[i - 1].strip().splitlines()
                last_line = header[-1] if header else ""
                m_name = re.search(r"([a-zA-Z0-9_./-]+\.[a-zA-Z0-9]{1,8})", last_line)
                code_lines = blocks[i].splitlines()
                lang_tag = code_lines[0].strip().lower() if code_lines else ""
                code_body = chr(10).join(code_lines[1:]) if len(code_lines) > 1 else ""
                if m_name and code_body.strip() and lang_tag != "python-run":
                    found_files.append((m_name.group(1), code_body))

        for fn, cnt in found_files:
            rel_path = Path(fn.strip().lstrip("/\\"))
            target_f = (pd / rel_path).resolve()
            if str(target_f).startswith(str(pd.resolve())):
                target_f.parent.mkdir(parents=True, exist_ok=True)
                target_f.write_text(cnt, encoding="utf-8")
                gf.append(rel_path.name if len(rel_path.parts) == 1 else str(rel_path).replace("\\", "/"))

        py_pat = r"(?:(?:<<<|>>>)RUN_PYTHON(?:>>>|<<<)?\s*(.*?)\s*(?:<<<|>>>)(?:END_PYTHON)?(?:>>>|<<<)|<run_python>\s*(.*?)\s*</run_python>|```python-run\s*(.*?)\s*```)"
        for m_py in re.findall(py_pat, reply, re.DOTALL):
            py_code = next((x for x in m_py if x and x.strip()), "")
            if not py_code:
                continue
            before = set(p.name for p in pd.iterdir() if p.is_file())
            try:
                subprocess.run([VENV_PYTHON, "-c", py_code], cwd=str(pd), timeout=60, check=False)
            except Exception as py_e:
                print("Blad skryptu:", py_e)
            after = set(p.name for p in pd.iterdir() if p.is_file())
            gf.extend(list(after - before))

        if len(gf) > 1 or any("/" in x for x in gf):
            pack_name = f"paczka_{int(time.time())}.zip"
            with zipfile.ZipFile(pd / pack_name, "w") as zf:
                for item in pd.rglob("*"):
                    if item.is_file() and not item.name.endswith(".zip"):
                        zf.write(item, arcname=item.relative_to(pd))
            gf.append(pack_name)

        cr = re.sub(pat, lambda m: f"\n📎 Utworzono: {m.group(1).strip()}\n", reply, flags=re.DOTALL)
        cr = re.sub(r'<file\s+path=["\'](.*?)["\']>\s*(.*?)\s*</file>', lambda m: f"\n📎 Utworzono: {m.group(1).strip()}\n", cr, flags=re.DOTALL)
        cr = re.sub(py_pat, "\n⚙️ Wykonano skrypt generatora plików.\n", cr, flags=re.DOTALL)
        h.append({"role": "assistant", "content": cr, "files": list(dict.fromkeys(gf))})
        proj.messages_json = json.dumps(h, ensure_ascii=False)
        db.commit()
        return {"history": h, "credits": u.credits_spec}
    except HTTPException:
        raise
    except Exception as err:
        import traceback
        traceback.print_exc()
        raise HTTPException(status_code=500, detail=f"Blad serwera: {type(err).__name__}: {err}")

@app.get("/api/projects/{pid}/files/{fn:path}")
def dl_file(pid: int, fn: str):
    fp = (WORKSPACES_DIR / str(pid) / fn.lstrip("/\\")).resolve()
    if not str(fp).startswith(str((WORKSPACES_DIR / str(pid)).resolve())) or not fp.exists():
        raise HTTPException(status_code=404, detail="Plik nie istnieje")
    return FileResponse(path=fp, filename=fp.name, media_type="application/octet-stream")

@app.post("/api/projects/{pid}/publish")
def pub_proj(pid: int, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == pid, Project.user_id == u.id).first()
    p.is_published = not p.is_published
    db.commit()
    return {"is_published": p.is_published}

@app.get("/api/published")
def get_pub(db: Session = Depends(get_db)):
    return db.query(Project).filter(Project.is_published == True).all()

@app.post("/api/published/{pid}/duplicate")
def dup_pub(pid: int, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    o = db.query(Project).filter(Project.id == pid, Project.is_published == True).first()
    cp = Project(user_id=u.id, author_name=u.username, title=f"{o.title} (Kopia)", agent_id=o.agent_id, model_name=o.model_name, messages_json=o.messages_json)
    db.add(cp)
    db.commit()
    db.refresh(cp)
    if (WORKSPACES_DIR / str(o.id)).exists():
        shutil.copytree(WORKSPACES_DIR / str(o.id), WORKSPACES_DIR / str(cp.id), dirs_exist_ok=True)
    return cp

@app.get("/api/published/{pid}/download_zip")
def dl_zip(pid: int, db: Session = Depends(get_db)):
    p = db.query(Project).filter(Project.id == pid, Project.is_published == True).first()
    zp = WORKSPACES_DIR / f"projekt_{pid}.zip"
    pd = WORKSPACES_DIR / str(pid)
    pd.mkdir(parents=True, exist_ok=True)
    (pd / "historia_czatu.json").write_text(p.messages_json, encoding="utf-8")
    with zipfile.ZipFile(zp, "w") as zf:
        for f in pd.rglob("*"):
            if f.is_file() and not f.name.endswith(".zip"):
                zf.write(f, arcname=f.relative_to(pd))
    return FileResponse(path=zp, filename=f"{p.title}.zip", media_type="application/zip")









class FileSaveReq(BaseModel):
    path: str
    content: str

class FolderCreateReq(BaseModel):
    folder_path: str

class GitCheckoutReq(BaseModel):
    commit_hash: str

class GithubSyncReq(BaseModel):
    repo_url: str
    token: str
    action: str  # "pull" lub "push"

class SelfImproveReq(BaseModel):
    instruction: str
    model_name: str

@app.get("/api/projects/{pid}/tree")
def get_project_tree(pid: int, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    proj = db.query(Project).filter(Project.id == pid, Project.user_id == u.id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Brak projektu")
    pd = WORKSPACES_DIR / str(proj.id)
    pd.mkdir(parents=True, exist_ok=True)
    files, folders = [], []
    for item in pd.rglob("*"):
        if ".git" in item.parts:
            continue
        rel = str(item.relative_to(pd)).replace("\\", "/")
        if item.is_dir():
            folders.append(rel)
        elif item.is_file():
            files.append(rel)
    return {"files": sorted(files), "folders": sorted(folders)}

@app.post("/api/projects/{pid}/create_folder")
def create_project_folder(pid: int, req: FolderCreateReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pd = (WORKSPACES_DIR / str(pid)).resolve()
    target_dir = (pd / req.folder_path.strip().lstrip("/\\")).resolve()
    if not str(target_dir).startswith(str(pd)):
        raise HTTPException(status_code=403, detail="Nieprawidlowa sciezka folderu")
    target_dir.mkdir(parents=True, exist_ok=True)
    (target_dir / ".gitkeep").touch(exist_ok=True)
    subprocess.run(["git", "init"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "add", "."], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "commit", "-m", f"Utworzono folder: {req.folder_path}"], cwd=str(pd), capture_output=True)
    return {"status": "created"}

@app.get("/api/projects/{pid}/file_content")
def get_file_content(pid: int, path: str, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pd = (WORKSPACES_DIR / str(pid)).resolve()
    fp = (pd / path.lstrip("/\\")).resolve()
    if not str(fp).startswith(str(pd)) or not fp.exists():
        raise HTTPException(status_code=404, detail="Brak pliku")
    try:
        return {"content": fp.read_text(encoding="utf-8")}
    except Exception:
        return {"content": "[Plik binarny - brak podgladu tekstowego]"}

@app.post("/api/projects/{pid}/file_save")
def save_file_content(pid: int, req: FileSaveReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pd = (WORKSPACES_DIR / str(pid)).resolve()
    fp = (pd / req.path.lstrip("/\\")).resolve()
    if not str(fp).startswith(str(pd)):
        raise HTTPException(status_code=403, detail="Bledna sciezka")
    fp.parent.mkdir(parents=True, exist_ok=True)
    fp.write_text(req.content, encoding="utf-8")
    subprocess.run(["git", "init"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "add", "."], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "commit", "-m", f"Zapisano plik: {req.path}"], cwd=str(pd), capture_output=True)
    return {"status": "saved"}

@app.get("/api/projects/{pid}/git_history")
def get_git_history(pid: int, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pd = (WORKSPACES_DIR / str(pid)).resolve()
    if not (pd / ".git").exists():
        return {"commits": []}
    res = subprocess.run(["git", "log", "--pretty=format:%h|%ad|%s", "--date=short", "-n", "25"], cwd=str(pd), capture_output=True, text=True)
    commits = []
    for line in res.stdout.splitlines():
        parts = line.split("|", 2)
        if len(parts) == 3:
            commits.append({"hash": parts[0], "date": parts[1], "msg": parts[2]})
    return {"commits": commits}

@app.post("/api/projects/{pid}/git_checkout")
def git_checkout(pid: int, req: GitCheckoutReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pd = (WORKSPACES_DIR / str(pid)).resolve()
    if not (pd / ".git").exists():
        raise HTTPException(status_code=400, detail="Brak historii wersji w projekcie")
    subprocess.run(["git", "checkout", req.commit_hash, "--", "."], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "add", "."], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "commit", "-m", f"Przywrocono wersje {req.commit_hash}"], cwd=str(pd), capture_output=True)
    return {"status": "restored"}

@app.post("/api/projects/{pid}/github_sync")
def github_sync(pid: int, req: GithubSyncReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pd = (WORKSPACES_DIR / str(pid)).resolve()
    pd.mkdir(parents=True, exist_ok=True)
    clean_url = req.repo_url.strip().replace("https://", "")
    auth_url = f"https://{req.token.strip()}@{clean_url}"
    subprocess.run(["git", "init"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", auth_url], cwd=str(pd), capture_output=True)
    if req.action == "pull":
        res = subprocess.run(["git", "pull", "origin", "main"], cwd=str(pd), capture_output=True, text=True)
        if res.returncode != 0:
            res = subprocess.run(["git", "pull", "origin", "master"], cwd=str(pd), capture_output=True, text=True)
        if res.returncode != 0:
            raise HTTPException(status_code=400, detail=f"Blad pobierania z GitHub: {res.stderr[:250]}")
        return {"status": "ok", "msg": "Pobrano pliki z prywatnego repozytorium GitHub!"}
    else:
        subprocess.run(["git", "add", "."], cwd=str(pd), capture_output=True)
        subprocess.run(["git", "commit", "-m", "Aktualizacja z AI Studio"], cwd=str(pd), capture_output=True)
        subprocess.run(["git", "branch", "-M", "main"], cwd=str(pd), capture_output=True)
        res = subprocess.run(["git", "push", "-u", "origin", "main", "--force"], cwd=str(pd), capture_output=True, text=True)
        if res.returncode != 0:
            raise HTTPException(status_code=400, detail=f"Blad wysylania na GitHub: {res.stderr[:250]}")
        return {"status": "ok", "msg": "Wyslano pliki do prywatnego repozytorium GitHub!"}

@app.post("/api/projects/{pid}/build")
def build_project(pid: int, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pd = (WORKSPACES_DIR / str(pid)).resolve()
    if (pd / "pom.xml").exists():
        res = subprocess.run(["mvn", "clean", "package"], cwd=str(pd), capture_output=True, text=True, shell=True)
        jars = list((pd / "target").glob("*.jar")) if (pd / "target").exists() else []
        if jars:
            dest = pd / jars[0].name
            shutil.copy2(jars[0], dest)
            return {"status": "ok", "artifact": jars[0].name}
        raise HTTPException(status_code=500, detail=f"Blad Maven Build: {res.stderr[-400:] or res.stdout[-400:]}")
    py_files = list(pd.glob("*.py"))
    if py_files:
        res = subprocess.run([VENV_PYTHON, "-m", "PyInstaller", "--onefile", py_files[0].name], cwd=str(pd), capture_output=True, text=True)
        exes = list((pd / "dist").glob("*.exe")) if (pd / "dist").exists() else []
        if exes:
            shutil.copy2(exes[0], pd / exes[0].name)
            return {"status": "ok", "artifact": exes[0].name}
        raise HTTPException(status_code=500, detail=f"Blad PyInstaller: {res.stderr[-400:]}")
    raise HTTPException(status_code=400, detail="Brak pliku pom.xml (Java/Minecraft) lub .py (Python) do zbudowania")

@app.post("/api/admin/self_improve")
def self_improve(req: SelfImproveReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    if not u.is_admin:
        raise HTTPException(status_code=403, detail="Tylko administrator OP moze uzywac samoulepszania")
    subprocess.run(["git", "add", "."], cwd=str(BASE_DIR), capture_output=True)
    subprocess.run(["git", "commit", "-m", "Backup przed samoulepszeniem AI"], cwd=str(BASE_DIR), capture_output=True)
    ensure_model_loaded(req.model_name)
    app_code = (BASE_DIR / "app" / "main.py").read_text(encoding="utf-8")[:12000]
    prompt = f"Jestes inzynierem rozwijajacym ten system AI Studio. Oto fragment main.py:\n{app_code}\n\nZadanie ulepszenia: {req.instruction}\nZaproponuj dokladny kod zmian lub nowy modul."
    chat_url = "http://" + "127.0.0.1" + ":" + "8080" + "/v1/chat/completions"
    resp = httpx.Client(trust_env=False).post(chat_url, json={"messages": [{"role": "user", "content": prompt}], "temperature": 0.3, "max_tokens": 2048}, timeout=None).json()
    return {"proposal": resp["choices"].pop(0)["message"]["content"]}


class VerifyCodeReq(BaseModel):
    level: int
    model_name: str
    target_file: str = ""
    original_prompt: str = ""

@app.get("/api/projects/{pid}/git_download/{commit_hash}")
def git_download_zip(pid: int, commit_hash: str, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    pd = (WORKSPACES_DIR / str(pid)).resolve()
    if not (pd / ".git").exists():
        raise HTTPException(status_code=400, detail="Brak historii Git w projekcie")
    if not re.match(r"^[a-fA-F0-9]{4,40}$", commit_hash):
        raise HTTPException(status_code=400, detail="Nieprawidlowy hash wersji")
    zip_out = WORKSPACES_DIR / f"wersja_{pid}_{commit_hash}.zip"
    res = subprocess.run(["git", "archive", "--format=zip", f"--output={zip_out}", commit_hash], cwd=str(pd), capture_output=True, text=True)
    if res.returncode != 0 or not zip_out.exists():
        raise HTTPException(status_code=500, detail="Nie udalo sie spakowac tej wersji")
    return FileResponse(path=zip_out, filename=f"projekt_{pid}_wersja_{commit_hash}.zip", media_type="application/zip")

@app.post("/api/projects/{pid}/verify_code")
def verify_project_code(pid: int, req: VerifyCodeReq, u: User = Depends(get_current_user), db: Session = Depends(get_db)):
    proj = db.query(Project).filter(Project.id == pid, Project.user_id == u.id).first()
    if not proj:
        raise HTTPException(status_code=404, detail="Brak projektu")
    check_and_consume_credit(u, req.model_name, db)
    ensure_model_loaded(req.model_name)
    pd = (WORKSPACES_DIR / str(pid)).resolve()

    files_to_check = []
    if req.target_file and (pd / req.target_file).is_file():
        files_to_check.append(pd / req.target_file)
    else:
        for item in pd.rglob("*"):
            if item.is_file() and ".git" not in item.parts and item.suffix.lower() in [".py", ".js", ".java", ".xml", ".yml", ".yaml", ".json", ".html", ".css", ".cpp", ".cs", ".ts"]:
                files_to_check.append(item)

    if not files_to_check:
        raise HTTPException(status_code=400, detail="Brak plikow tekstowych z kodem do sprawdzenia w projekcie")

    code_bundle = ""
    for fp in files_to_check[:8]:
        rel = str(fp.relative_to(pd)).replace("\\", "/")
        code_bundle += f"\n<<<FILE:{rel}>>>\n{fp.read_text(encoding='utf-8', errors='ignore')[:6000]}\n<<<END_FILE>>>\n"

    level_prompts = {
        1: "POZIOM 1 (Skladnia i biblioteki): Zweryfikuj kod pod katem blednych komend, literowek w skladni oraz poprawnosci uzytych bibliotek i importow. Popraw wszystkie bledy.",
        2: "POZIOM 2 (Logika wyrazen): Sprawdz komendy pod wzgledem calych wyrazen i blokow logicznych, ktore tworza (petle, warunki, typy danych, wywolania funkcji). Popraw wszelkie bledy logiczne i skladniowe.",
        3: f"POZIOM 3 (Pelny audyt dzialania i zgodnosci z promptem): Sprawdz skladnie, biblioteki, cale wyrazenia, realne dzialanie kodu oraz jego pelna zgodnosc z zadaniem uzytkownika: '{req.original_prompt}'. Popraw wszystko, aby dzialalo w 100% zgodnie z celem."
    }
    inst = level_prompts.get(req.level, level_prompts[1])
    fresh_system = (
        "Jestes niezaleznym audytorem kodu (swieza sesja weryfikacyjna). "
        "Przeanalizuj ponizsze pliki, wypisz krotko wykryte bledy, a nastepnie ZAWSZE zwroc poprawione wersje plikow w dokladnym formacie:\n"
        "<<<FILE:sciezka/plik.ext>>>\npoprawiona cala tresc pliku\n<<<END_FILE>>>"
    )
    fresh_messages = [
        {"role": "system", "content": fresh_system},
        {"role": "user", "content": f"{inst}\n\nPliki do weryfikacji:{code_bundle}"}
    ]

    chat_url = "http://" + "127.0.0.1" + ":" + "8080" + "/v1/chat/completions"
    raw_resp = httpx.Client(trust_env=False).post(chat_url, json={"messages": fresh_messages, "temperature": 0.2, "max_tokens": 4096}, timeout=None)
    if raw_resp.status_code != 200:
        raise HTTPException(status_code=500, detail=f"Blad modelu podczas weryfikacji: {raw_resp.text[:200]}")

    reply = raw_resp.json()["choices"].pop(0)["message"]["content"]
    pat = r"<<<FILE:(.*?)>>>\s*(.*?)\s*<<<END_FILE>>>"
    updated_files = []
    for fn, cnt in re.findall(pat, reply, re.DOTALL):
        rel_path = Path(fn.strip().lstrip("/\\"))
        target_f = (pd / rel_path).resolve()
        if str(target_f).startswith(str(pd)):
            target_f.parent.mkdir(parents=True, exist_ok=True)
            target_f.write_text(cnt, encoding="utf-8")
            updated_files.append(str(rel_path).replace("\\", "/"))

    if updated_files:
        subprocess.run(["git", "init"], cwd=str(pd), capture_output=True)
        subprocess.run(["git", "add", "."], cwd=str(pd), capture_output=True)
        subprocess.run(["git", "commit", "-m", f"✅ Audyt AI (Poziom {req.level}): {', '.join(updated_files)}"], cwd=str(pd), capture_output=True)

    summary = re.sub(pat, lambda m: f"\n✅ Poprawiono plik: {m.group(1).strip()}\n", reply, flags=re.DOTALL)
    return {"summary": summary, "updated_files": updated_files, "credits": u.credits_spec}
