import os, sys, shutil, threading, subprocess
from pathlib import Path
from tkinter import filedialog, messagebox, colorchooser
from PIL import Image, ImageTk
import customtkinter as ctk
from config import WORKSPACES_DIR, load_config, save_config
import engine, deploy, gui_agent

class AIStudioApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        ctk.set_appearance_mode(self.cfg.get("appearance_mode", "Dark"))
        ctk.set_default_color_theme(self.cfg.get("color_theme", "blue"))
        self.title(self.cfg.get("app_title", "⚡ AI Studio"))
        self.after(50, lambda: self.state("zoomed"))
        self._apply_window_icon()
        self.current_pid, self.projects_map, self.git_commits = None, {}, []
        self.buttons_registry, self.bg_photo = {}, None
        self._build_ui()
        self.apply_custom_theme()
        self.refresh_models()
        self.refresh_projects()

    def _apply_window_icon(self):
        ico = self.cfg.get("app_icon", "").strip()
        if ico and Path(ico).exists():
            try:
                if ico.lower().endswith(".ico"): self.iconbitmap(ico)
                else:
                    img = ImageTk.PhotoImage(Image.open(ico))
                    self.iconphoto(False, img); self._icon_ref = img
            except Exception: pass

    def _build_ui(self):
        lbls = self.cfg.get("btn_labels", {})
        self.bg_label = ctk.CTkLabel(self, text=""); self.bg_label.place(x=0, y=0, relwidth=1, relheight=1)
        self.top_bar = ctk.CTkFrame(self, height=50, corner_radius=0); self.top_bar.pack(fill="x")
        self.status_lbl = ctk.CTkLabel(self.top_bar, text="⏳ Ollama...", font=ctk.CTkFont(size=12, weight="bold")); self.status_lbl.pack(side="left", padx=10)
        self.proj_var = ctk.StringVar()
        self.proj_menu = ctk.CTkOptionMenu(self.top_bar, variable=self.proj_var, values=["Brak"], command=self.on_select_project, width=155); self.proj_menu.pack(side="left", padx=3)
        self.buttons_registry["new_proj"] = ctk.CTkButton(self.top_bar, text="+ Projekt", width=75, command=self.new_project); self.buttons_registry["new_proj"].pack(side="left", padx=2)
        self.model_var = ctk.StringVar()
        self.model_menu = ctk.CTkOptionMenu(self.top_bar, variable=self.model_var, values=["Brak modeli"], width=180); self.model_menu.pack(side="left", padx=3)
        self.buttons_registry["refresh"] = ctk.CTkButton(self.top_bar, text="🔄", width=34, command=self.refresh_models); self.buttons_registry["refresh"].pack(side="left", padx=2)

        self.lang_var = ctk.StringVar(value="Auto")
        ctk.CTkOptionMenu(self.top_bar, variable=self.lang_var, values=["Auto", "Polski", "Angielski", "Amerykanski", "Niemiecki", "Hiszpanski"], width=110).pack(side="left", padx=3)
        self.net_var = ctk.BooleanVar(value=False); ctk.CTkCheckBox(self.top_bar, text="🌐 Sieć", variable=self.net_var, width=60).pack(side="left", padx=3)
        self.buttons_registry["build"] = ctk.CTkButton(self.top_bar, text=lbls.get("build", "🔨 Build"), width=75, command=self.run_build); self.buttons_registry["build"].pack(side="left", padx=2)
        self.git_var = ctk.StringVar(value="🕒 Wersje (0)")
        self.git_menu = ctk.CTkOptionMenu(self.top_bar, variable=self.git_var, values=["🕒 Wersje (0)"], command=self.on_restore_git, width=155); self.git_menu.pack(side="left", padx=3)
        self.buttons_registry["zip"] = ctk.CTkButton(self.top_bar, text="⬇ ZIP", width=55, command=self.export_zip); self.buttons_registry["zip"].pack(side="left", padx=2)
        self.buttons_registry["audit"] = ctk.CTkButton(self.top_bar, text=lbls.get("audit", "🔍 Sprawdź"), width=85, command=self.open_audit_window); self.buttons_registry["audit"].pack(side="left", padx=2)
        self.buttons_registry["github"] = ctk.CTkButton(self.top_bar, text=lbls.get("github", "🐙 GitHub"), width=80, command=self.open_github_dialog); self.buttons_registry["github"].pack(side="left", padx=2)
        self.buttons_registry["publish"] = ctk.CTkButton(self.top_bar, text="🚀 Publikuj", width=85, command=self.open_publish_window); self.buttons_registry["publish"].pack(side="left", padx=2)
        self.buttons_registry["wol"] = ctk.CTkButton(self.top_bar, text="⚡ Wybudź", width=80, fg_color="#d97706", command=self.wake_server_action); self.buttons_registry["wol"].pack(side="left", padx=2)
        self.buttons_registry["gui_bot"] = ctk.CTkButton(self.top_bar, text="🖱️ Agent GUI", width=90, fg_color="#0284c7", command=self.open_gui_agent_window); self.buttons_registry["gui_bot"].pack(side="left", padx=2)
        self.buttons_registry["settings"] = ctk.CTkButton(self.top_bar, text=lbls.get("settings", "🎨 Ustawienia"), width=105, command=self.open_settings_window); self.buttons_registry["settings"].pack(side="right", padx=(3, 10))
        self.buttons_registry["self_edit"] = ctk.CTkButton(self.top_bar, text=lbls.get("self_edit", "🧬 Self-Edycja"), width=110, fg_color="#7e22ce", command=self.open_self_edit_window); self.buttons_registry["self_edit"].pack(side="right", padx=3)

        self.body_frame = ctk.CTkFrame(self, fg_color="transparent"); self.body_frame.pack(fill="both", expand=True, padx=10, pady=10)
        self.body_frame.grid_columnconfigure(0, weight=12); self.body_frame.grid_columnconfigure(1, weight=10); self.body_frame.grid_rowconfigure(0, weight=1)
        self.chat_frame = ctk.CTkFrame(self.body_frame); self.chat_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6))
        self.chat_box = ctk.CTkTextbox(self.chat_frame, font=ctk.CTkFont(family="Segoe UI", size=int(self.cfg.get("font_size", 13))), wrap="word", state="disabled"); self.chat_box.pack(fill="both", expand=True, padx=8, pady=(8, 6))
        ib = ctk.CTkFrame(self.chat_frame, fg_color="transparent"); ib.pack(fill="x", padx=8, pady=(0, 8))
        self.buttons_registry["upload"] = ctk.CTkButton(ib, text="📎 Wgraj", width=75, command=self.upload_file); self.buttons_registry["upload"].pack(side="left", padx=(0, 6))
        self.msg_entry = ctk.CTkEntry(ib, placeholder_text="Napisz polecenie, kod lub wygeneruj plik...", height=38); self.msg_entry.pack(side="left", fill="x", expand=True, padx=(0, 6)); self.msg_entry.bind("<Return>", lambda e: self.send_message())
        self.send_btn = ctk.CTkButton(ib, text=lbls.get("send", "WYŚLIJ"), width=95, height=38, command=self.send_message); self.send_btn.pack(side="right"); self.buttons_registry["send"] = self.send_btn

        self.ed_frame = ctk.CTkFrame(self.body_frame); self.ed_frame.grid(row=0, column=1, sticky="nsew", padx=(6, 0))
        et = ctk.CTkFrame(self.ed_frame, fg_color="transparent"); et.pack(fill="x", padx=8, pady=(8, 6))
        self.file_var = ctk.StringVar(value="-- Wybierz plik --")
        self.file_menu = ctk.CTkOptionMenu(et, variable=self.file_var, values=["-- Wybierz plik --"], command=self.load_editor_file, width=190); self.file_menu.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.buttons_registry["repo"] = ctk.CTkButton(et, text="📂+ Repo", width=70, command=self.import_repo_folder); self.buttons_registry["repo"].pack(side="left", padx=2)
        self.buttons_registry["folder"] = ctk.CTkButton(et, text="📁+", width=38, command=self.create_folder); self.buttons_registry["folder"].pack(side="left", padx=2)
        self.buttons_registry["file"] = ctk.CTkButton(et, text="📄+", width=38, command=self.create_file); self.buttons_registry["file"].pack(side="left", padx=2)
        self.buttons_registry["save"] = ctk.CTkButton(et, text="💾 Zapisz", width=72, command=self.save_editor_file); self.buttons_registry["save"].pack(side="left", padx=2)
        self.buttons_registry["download"] = ctk.CTkButton(et, text="⬇", width=36, command=self.export_single_file); self.buttons_registry["download"].pack(side="left", padx=2)
        self.code_editor = ctk.CTkTextbox(self.ed_frame, font=ctk.CTkFont(family="Consolas", size=int(self.cfg.get("editor_font_size", 13))), wrap="none"); self.code_editor.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    def apply_custom_theme(self):
        c = self.cfg; self.title(c.get("app_title", "⚡ AI Studio")); self._apply_window_icon()
        if c.get("c_bg"): self.configure(fg_color=c["c_bg"])
        if c.get("c_topbar"): self.top_bar.configure(fg_color=c["c_topbar"])
        if c.get("c_chat"): self.chat_box.configure(fg_color=c["c_chat"])
        if c.get("c_editor"): self.code_editor.configure(fg_color=c["c_editor"])
        bg_img = c.get("bg_image", "").strip()
        if bg_img and Path(bg_img).exists():
            try:
                pil_im = Image.open(bg_img)
                self.bg_photo = ctk.CTkImage(light_image=pil_im, dark_image=pil_im, size=(1920, 1080)); self.bg_label.configure(image=self.bg_photo)
            except Exception: pass
        else: self.bg_label.configure(image=None)
        base_btn, custom_btns, lbls = c.get("c_btn", ""), c.get("btn_colors", {}), c.get("btn_labels", {})
        for key, btn in self.buttons_registry.items():
            col = custom_btns.get(key) or base_btn
            if col: btn.configure(fg_color=col)
            if key in lbls and lbls[key]: btn.configure(text=lbls[key])

    def refresh_models(self):
        threading.Thread(target=lambda: self.after(0, lambda: self._apply_models(*engine.fetch_models())), daemon=True).start()

    def _apply_models(self, ok, models):
        self.status_lbl.configure(text=f"🟢 Ollama ({len(models)})" if ok and models else "🔴 Brak Ollamy", text_color="#4ade80" if ok and models else "#f87171")
        self.model_menu.configure(values=models if models else ["Brak połączenia"])
        if models and self.model_var.get() not in models: self.model_var.set(models[0])

    def refresh_projects(self):
        projs = engine.list_projects() or [engine.create_project("Mój Projekt")]
        self.projects_map = {p["name"]: p["id"] for p in projs}
        names = list(self.projects_map.keys()); self.proj_menu.configure(values=names)
        if not self.current_pid or self.current_pid not in self.projects_map.values(): self.proj_var.set(names[0]); self.on_select_project(names[0])

    def on_select_project(self, name):
        self.current_pid = self.projects_map.get(name)
        if self.current_pid: self.render_chat(engine.load_project(self.current_pid).get("history", [])); self.refresh_workspace()

    def new_project(self):
        name = ctk.CTkInputDialog(text="Nazwa projektu:", title="Nowy Projekt").get_input()
        if name: p = engine.create_project(name); self.current_pid = p["id"]; self.refresh_projects(); self.proj_var.set(p["name"]); self.on_select_project(p["name"])

    def render_chat(self, hist):
        self.chat_box.configure(state="normal"); self.chat_box.delete("1.0", "end")
        for m in hist:
            self.chat_box.insert("end", f"{self.cfg.get('user_name','Ty') if m['role']=='user' else '🤖 AI'}:\n{m.get('content','')}\n")
            if m.get("files"): self.chat_box.insert("end", f"📦 Pliki: {', '.join(m['files'])}\n")
            self.chat_box.insert("end", "-" * 60 + "\n")
        self.chat_box.see("end"); self.chat_box.configure(state="disabled")

    def send_message(self):
        msg, model = self.msg_entry.get().strip(), self.model_var.get()
        if not msg or not self.current_pid or model == "Brak połączenia": return
        self.msg_entry.delete(0, "end"); self.send_btn.configure(state="disabled", text="⏳...")
        lmap = {"Auto":"auto","Polski":"pl","Angielski":"en","Amerykanski":"us","Niemiecki":"de","Hiszpanski":"es"}
        lang, net = lmap.get(self.lang_var.get(), "auto"), self.net_var.get()
        self.chat_box.configure(state="normal"); self.chat_box.insert("end", f"{self.cfg.get('user_name','Ty')}:\n{msg}\n⏳ AI pracuje...\n" + "-"*60 + "\n"); self.chat_box.see("end"); self.chat_box.configure(state="disabled")
        def work():
            try:
                meta = engine.send_chat_message(self.current_pid, msg, model, lang, net)
                self.after(0, lambda: (self.send_btn.configure(state="normal", text=self.cfg.get("btn_labels",{}).get("send","WYŚLIJ")), self.render_chat(meta.get("history", [])), self.refresh_workspace()))
            except Exception as e:
                self.after(0, lambda: (self.send_btn.configure(state="normal", text=self.cfg.get("btn_labels",{}).get("send","WYŚLIJ")), messagebox.showerror("Błąd AI", str(e))))
        threading.Thread(target=work, daemon=True).start()

    def refresh_workspace(self):
        if not self.current_pid: return
        pd = WORKSPACES_DIR / self.current_pid; pd.mkdir(parents=True, exist_ok=True)
        files = sorted([str(i.relative_to(pd)).replace("\\", "/") for i in pd.rglob("*") if i.is_file() and ".git" not in i.parts and i.name != ".project_meta.json"])
        self.file_menu.configure(values=files if files else ["-- Brak plików --"])
        if files and self.file_var.get() not in files: self.file_var.set(files[0]); self.load_editor_file(files[0])
        self.git_commits = engine.get_git_history(self.current_pid)
        self.git_menu.configure(values=[f"{c['date']} [{c['hash']}] {c['msg'][:25]}" for c in self.git_commits] or ["🕒 Wersje (0)"])
        self.git_var.set(f"🕒 Wersje ({len(self.git_commits)})")

    def load_editor_file(self, rel):
        fp = WORKSPACES_DIR / str(self.current_pid) / str(rel)
        if fp.is_file():
            self.code_editor.delete("1.0", "end")
            try: self.code_editor.insert("1.0", fp.read_text(encoding="utf-8"))
            except Exception: self.code_editor.insert("1.0", "[Plik binarny]")

    def save_editor_file(self):
        rel = self.file_var.get()
        if not self.current_pid or rel.startswith("--"): return
        pd = WORKSPACES_DIR / self.current_pid; fp = pd / rel; fp.parent.mkdir(parents=True, exist_ok=True)
        fp.write_text(self.code_editor.get("1.0", "end-1c"), encoding="utf-8")
        engine.git_commit(pd, f"Edycja: {rel}"); self.refresh_workspace(); messagebox.showinfo("Zapisano", f"Zapisano {rel}")

    def import_repo_folder(self):
        if not self.current_pid: return
        fld = filedialog.askdirectory(title="Wybierz folder jako repozytorium")
        if fld: engine.import_folder_as_repo(self.current_pid, fld); self.refresh_workspace()

    def create_folder(self):
        fld = ctk.CTkInputDialog(text="Ścieżka folderu:", title="Nowy Folder").get_input()
        if fld and self.current_pid:
            pd = WORKSPACES_DIR / self.current_pid; t = pd / fld.strip().lstrip("/\\"); t.mkdir(parents=True, exist_ok=True); (t/".gitkeep").touch()
            engine.git_commit(pd, f"Folder: {fld}"); self.refresh_workspace()

    def create_file(self):
        fn = ctk.CTkInputDialog(text="Ścieżka pliku:", title="Nowy Plik").get_input()
        if fn and self.current_pid:
            pd = WORKSPACES_DIR / self.current_pid; t = pd / fn.strip().lstrip("/\\"); t.parent.mkdir(parents=True, exist_ok=True); t.write_text("", encoding="utf-8")
            engine.git_commit(pd, f"Plik: {fn}"); self.refresh_workspace(); self.file_var.set(fn.strip().lstrip("/\\")); self.load_editor_file(fn.strip().lstrip("/\\"))

    def upload_file(self):
        src = filedialog.askopenfilename()
        if src and self.current_pid:
            dest = WORKSPACES_DIR / self.current_pid / Path(src).name; shutil.copy2(src, dest)
            meta = engine.load_project(self.current_pid); meta["history"].append({"role":"user","content":f"📤 Wgrano: {dest.name}","files":[dest.name]}); engine.save_project(self.current_pid, meta)
            self.render_chat(meta["history"]); self.refresh_workspace()

    def export_single_file(self):
        rel = self.file_var.get()
        if self.current_pid and not rel.startswith("--"):
            src = WORKSPACES_DIR / self.current_pid / rel; dst = filedialog.asksaveasfilename(initialfile=src.name)
            if dst: shutil.copy2(src, dst)

    def on_restore_git(self, lbl):
        for c in self.git_commits:
            if f"[{c['hash']}]" in lbl and messagebox.askyesno("Git", f"Przywrócić wersję {c['hash']}?"):
                engine.restore_git_version(self.current_pid, c["hash"]); self.refresh_workspace(); self.load_editor_file(self.file_var.get()); break

    def export_zip(self):
        if self.git_commits:
            h = self.git_commits[0]["hash"]; dst = filedialog.asksaveasfilename(initialfile=f"projekt_{h}.zip", defaultextension=".zip")
            if dst: engine.export_git_zip(self.current_pid, h, dst); messagebox.showinfo("ZIP", "Zapisano paczkę!")

    def run_build(self):
        if self.current_pid: threading.Thread(target=lambda: self.after(0, lambda: self._build_done()), daemon=True).start()
    def _build_done(self):
        try: art = engine.build_project(self.current_pid); self.refresh_workspace(); messagebox.showinfo("Build", f"Skompilowano: {art}")
        except Exception as e: messagebox.showerror("Build Błąd", str(e))

    def open_github_dialog(self):
        if not self.current_pid: return
        w = ctk.CTkToplevel(self); w.title("🐙 Integracja z kontem GitHub"); w.geometry("500x360"); w.grab_set()
        meta = engine.load_project(self.current_pid)
        ctk.CTkLabel(w, text="Podpięte repozytorium tego projektu (każda sprawdzona wersja ✅ trafia tu automatycznie):").pack(anchor="w", padx=15, pady=(10, 2))
        u = ctk.CTkEntry(w, placeholder_text="https://github.com")
        u.insert(0, meta.get("github_repo", "")); u.pack(fill="x", padx=15, pady=4)

        def save_link():
            meta["github_repo"] = u.get().strip(); engine.save_project(self.current_pid, meta)
            messagebox.showinfo("Zapisano", "Podpięto repozytorium pod projekt!")

        ctk.CTkButton(w, text="🔗 Zapisz powiązanie z projektem", command=save_link).pack(fill="x", padx=15, pady=4)

        ctk.CTkLabel(w, text="Lub utwórz zupełnie nowe repozytorium na Twoim koncie GitHub:").pack(anchor="w", padx=15, pady=(12, 2))
        new_r = ctk.CTkEntry(w, placeholder_text="Nazwa nowego repozytorium (np. moj-projekt-ai)"); new_r.pack(fill="x", padx=15, pady=4)
        priv_var = ctk.BooleanVar(value=True)
        ctk.CTkCheckBox(w, text="Repozytorium prywatne (Private)", variable=priv_var).pack(anchor="w", padx=15, pady=2)

        def create_and_push():
            try:
                url = deploy.github_create_repo(new_r.get(), priv_var.get())
                u.delete(0, "end"); u.insert(0, url)
                meta["github_repo"] = url; engine.save_project(self.current_pid, meta)
                deploy.github_push_verified_version(self.current_pid, url, "v1.0-init")
                messagebox.showinfo("Sukces", f"Utworzono repozytorium i wysłano pliki:\n{url}")
            except Exception as e: messagebox.showerror("Błąd GitHub", str(e))

        ctk.CTkButton(w, text="✨ Utwórz nowe repo na GitHub i wyślij projekt", fg_color="#15803d", command=create_and_push).pack(fill="x", padx=15, pady=8)

        b_row = ctk.CTkFrame(w, fg_color="transparent"); b_row.pack(fill="x", padx=15, pady=4)
        ctk.CTkButton(b_row, text="⬇ Pobierz zmiany (Pull)", command=lambda: (engine.github_sync(self.current_pid, u.get(), load_config().get("github_token",""), "pull"), self.refresh_workspace(), messagebox.showinfo("OK", "Pobrano!"))).pack(side="left", expand=True, padx=4)
        ctk.CTkButton(b_row, text="⬆ Wyślij teraz (Push)", command=lambda: (deploy.github_push_verified_version(self.current_pid, u.get()), messagebox.showinfo("OK", "Wysłano na GitHub!"))).pack(side="right", expand=True, padx=4)

    def open_audit_window(self):
        if not self.current_pid: return
        w = ctk.CTkToplevel(self); w.title("🔍 Audyt Kodu"); w.geometry("520x440"); w.grab_set()
        mv = ctk.StringVar(value=self.model_var.get()); ctk.CTkOptionMenu(w, variable=mv, values=self.model_menu.cget("values")).pack(fill="x", padx=15, pady=8)
        lv = ctk.StringVar(value="1: Składnia i biblioteki"); ctk.CTkOptionMenu(w, variable=lv, values=["1: Składnia i biblioteki","2: Całe wyrażenia i logika","3: Działanie + zgodność z promptem"]).pack(fill="x", padx=15, pady=4)
        sc = ctk.StringVar(value="Cały projekt"); ctk.CTkOptionMenu(w, variable=sc, values=["Cały projekt","Tylko plik z edytora"]).pack(fill="x", padx=15, pady=4)
        pr = ctk.CTkEntry(w, placeholder_text="Prompt celu..."); pr.pack(fill="x", padx=15, pady=4)
        rb = ctk.CTkTextbox(w); rb.pack(fill="both", expand=True, padx=15, pady=6)
        def run():
            rb.delete("1.0", "end"); rb.insert("1.0", "⏳ Sprawdzanie...")
            def work():
                try:
                    s, up = engine.run_code_audit(self.current_pid, int(lv.get()[0]), mv.get(), self.file_var.get() if sc.get()!="Cały projekt" else "", pr.get())
                    self.after(0, lambda: (rb.delete("1.0","end"), rb.insert("1.0", f"✅ Poprawiono: {', '.join(up)}\n\n{s}" if up else f"ℹ️ Brak poprawek.\n\n{s}"), self.refresh_workspace(), self.load_editor_file(self.file_var.get())))
                except Exception as e: self.after(0, lambda: messagebox.showerror("Błąd", str(e)))
            threading.Thread(target=work, daemon=True).start()
        ctk.CTkButton(w, text="🚀 Uruchom audyt", command=run).pack(pady=8)

    def open_self_edit_window(self):
        w = ctk.CTkToplevel(self); w.title("🧬 Self-Edycja + Wbudowany Terminal"); w.geometry("1050x750"); w.grab_set()
        top = ctk.CTkFrame(w, fg_color="transparent"); top.pack(fill="x", padx=12, pady=6)
        f_var = ctk.StringVar(value="app_gui.py")
        ctk.CTkOptionMenu(top, variable=f_var, values=["app_gui.py", "engine.py", "config.py"], command=lambda fn: load_src(fn), width=140).pack(side="left", padx=4)
        ver_var = ctk.StringVar(value="🕒 Kontrola wersji (0)")
        ver_menu = ctk.CTkOptionMenu(top, variable=ver_var, values=["🕒 Kontrola wersji (0)"], width=250); ver_menu.pack(side="left", padx=4)
        def refresh_git():
            res = subprocess.run(["git", "log", "--pretty=format:%h|%ad|%s", "--date=format:%Y-%m-%d %H:%M", "-n", "30"], cwd=r"C:\AI_System\native_app", capture_output=True, text=True)
            items = [f"[{l.split('|')[0]}] {l.split('|')[1]} | {l.split('|', 2)[2][:25]}" for l in res.stdout.splitlines() if len(l.split('|')) == 3]
            ver_menu.configure(values=items or ["🕒 Kontrola wersji (0)"]); ver_var.set(f"🕒 Kontrola wersji ({len(items)})")
        def restore_ver(lbl):
            if "[" in lbl:
                h = lbl.split("[")[1].split("]")[0]
                if messagebox.askyesno("Kontrola wersji", f"Przywrócić wersję {h}?"):
                    subprocess.run(["git", "checkout", h, "--", "."], cwd=r"C:\AI_System\native_app", capture_output=True); load_src(f_var.get())
        ver_menu.configure(command=restore_ver)
        def save_src():
            fn = f_var.get(); target = Path(r"C:\AI_System\native_app") / fn
            engine.git_commit(Path(r"C:\AI_System\native_app"), f"Ręczny zapis {fn}"); target.write_text(ed.get("1.0", "end-1c"), encoding="utf-8"); refresh_git()
        def restart_app(): w.destroy(); self.destroy(); os.execl(sys.executable, sys.executable, *sys.argv)
        ctk.CTkButton(top, text="💾 Zapisz", width=80, command=save_src).pack(side="left", padx=4)
        ctk.CTkButton(top, text="🔄 Restartuj aplikację", fg_color="#15803d", command=restart_app).pack(side="right", padx=4)
        ai_bar = ctk.CTkFrame(w); ai_bar.pack(fill="x", padx=12, pady=(0, 6))
        ai_prompt = ctk.CTkEntry(ai_bar, placeholder_text="Co AI ma dopisać lub zmienić w wybranym pliku..."); ai_prompt.pack(side="left", fill="x", expand=True, padx=8, pady=6)
        ai_btn = ctk.CTkButton(ai_bar, text="🤖 Zmień przez AI", width=140); ai_btn.pack(side="right", padx=8, pady=6)
        ed = ctk.CTkTextbox(w, font=ctk.CTkFont(family="Consolas", size=12), wrap="none"); ed.pack(fill="both", expand=True, padx=12, pady=(0, 6))
        term_frame = ctk.CTkFrame(w); term_frame.pack(fill="x", padx=12, pady=(0, 10))
        term_out = ctk.CTkTextbox(term_frame, height=110, font=ctk.CTkFont(family="Consolas", size=11), fg_color="#050806", text_color="#4ade80"); term_out.pack(fill="x", padx=6, pady=(6, 4))
        t_bar = ctk.CTkFrame(term_frame, fg_color="transparent"); t_bar.pack(fill="x", padx=6, pady=(0, 6))
        t_cmd = ctk.CTkEntry(t_bar, placeholder_text="Komenda terminala (np. git status, pip list)..."); t_cmd.pack(side="left", fill="x", expand=True, padx=(0, 6))
        def run_term():
            cmd = t_cmd.get().strip()
            if not cmd: return
            t_cmd.delete(0, "end"); term_out.insert("end", f"\n> {cmd}\n"); term_out.see("end")
            def work_t():
                r = subprocess.run(cmd, cwd=r"C:\AI_System\native_app", shell=True, capture_output=True, text=True)
                self.after(0, lambda: (term_out.insert("end", ((r.stdout + r.stderr).strip() or "[OK]") + "\n"), term_out.see("end")))
            threading.Thread(target=work_t, daemon=True).start()
        t_cmd.bind("<Return>", lambda e: run_term()); ctk.CTkButton(t_bar, text="▶ Wykonaj", width=85, command=run_term).pack(side="right")
        def load_src(fn):
            t = Path(r"C:\AI_System\native_app") / fn; ed.delete("1.0", "end")
            if t.exists(): ed.insert("1.0", t.read_text(encoding="utf-8"))
        def run_ai_mod():
            inst, model = ai_prompt.get().strip(), self.model_var.get()
            if not inst or model == "Brak połączenia": return
            ai_btn.configure(state="disabled", text="⏳ AI pisze...")
            def work():
                try:
                    nc = engine.ai_self_edit_code(f_var.get(), inst, model)
                    self.after(0, lambda: (ai_btn.configure(state="normal", text="🤖 Zmień przez AI"), ed.delete("1.0", "end"), ed.insert("1.0", nc), refresh_git(), messagebox.showinfo("Sukces", "AI zaktualizowało kod!")))
                except Exception as e: self.after(0, lambda: (ai_btn.configure(state="normal", text="🤖 Zmień przez AI"), messagebox.showerror("Błąd", str(e))))
            threading.Thread(target=work, daemon=True).start()
        ai_btn.configure(command=run_ai_mod); load_src("app_gui.py"); refresh_git()

    def open_gui_agent_window(self):
        if not self.current_pid: return
        w = ctk.CTkToplevel(self); w.title("🖱️ Uniwersalny Agent GUI (Sterowanie Programami)"); w.geometry("540x420"); w.grab_set()
        apps = load_config().get("allowed_apps", [])
        ctk.CTkLabel(w, text="Wybierz aplikację z listy (dodane w Ustawieniach -> Aplikacje AI):").pack(anchor="w", padx=15, pady=(10, 2))
        app_var = ctk.StringVar(value=apps[0] if apps else "Brak (użyj obecnego okna)")
        ctk.CTkOptionMenu(w, variable=app_var, values=apps + ["Brak (użyj obecnego okna)"]).pack(fill="x", padx=15)

        ctk.CTkLabel(w, text="Model wizyjny Ollama (np. qwen2.5vl:7b lub llama3.2-vision):").pack(anchor="w", padx=15, pady=(8, 2))
        mv = ctk.StringVar(value=self.model_var.get())
        ctk.CTkOptionMenu(w, variable=mv, values=self.model_menu.cget("values")).pack(fill="x", padx=15)

        ctk.CTkLabel(w, text="Opisz zadanie, które AI ma wykonać w tym programie:").pack(anchor="w", padx=15, pady=(8, 2))
        task_e = ctk.CTkEntry(w, placeholder_text="Np. Utwórz nowy element, kliknij Eksportuj lub zatwierdź zmiany...")
        task_e.pack(fill="x", padx=15)

        log_box = ctk.CTkTextbox(w, height=140); log_box.pack(fill="both", expand=True, padx=15, pady=8)
        run_b = ctk.CTkButton(w, text="▶ Uruchom Agenta GUI (Ruch myszy w róg przerywa)")
        run_b.pack(pady=(0, 10))

        def start_gui():
            exe = "" if app_var.get().startswith("Brak") else app_var.get()
            tsk = task_e.get().strip()
            if not tsk: return
            run_b.configure(state="disabled", text="⏳ Agent działa na ekranie...")
            log_box.delete("1.0", "end"); log_box.insert("1.0", "⏳ Uruchamianie i analiza ekranu...\n")
            def work():
                try:
                    res = gui_agent.execute_gui_task(self.current_pid, exe, tsk, mv.get())
                    self.after(0, lambda: (run_b.configure(state="normal", text="▶ Uruchom Agenta GUI"), log_box.insert("end", res), self.refresh_workspace()))
                except Exception as e:
                    self.after(0, lambda: (run_b.configure(state="normal", text="▶ Uruchom Agenta GUI"), messagebox.showerror("Błąd Agenta GUI", str(e))))
            threading.Thread(target=work, daemon=True).start()
        run_b.configure(command=start_gui)

    def wake_server_action(self):
        c = load_config()
        mac = c.get("server_mac", "").strip()
        if not mac:
            return messagebox.showwarning("Brak adresu MAC", "Wpisz adres MAC karty sieciowej serwera w Ustawieniach -> Silnik AI!")
        try:
            deploy.wake_on_lan(mac, c.get("server_broadcast", "255.255.255.255"))
            messagebox.showinfo("Wake-on-LAN", f"Wysłano magiczny pakiet wybudzający z hibernacji na adres MAC: {mac}!")
        except Exception as e:
            messagebox.showerror("Błąd WoL", str(e))

    def open_publish_window(self):
        if not self.current_pid: return
        w = ctk.CTkToplevel(self); w.title("🚀 Publikacja Projektu na Hosting"); w.geometry("520x420"); w.grab_set()
        tabs = ctk.CTkTabview(w); tabs.pack(fill="both", expand=True, padx=12, pady=12)
        t_net, t_ftp = tabs.add("🌐 Netlify (Darmowy Hosting WWW)"), tabs.add("📡 Własny Hosting / FTP")

        ctk.CTkLabel(t_net, text="Token API Netlify (Personal Access Token):").pack(anchor="w", padx=10, pady=(8, 2))
        nt_tok = ctk.CTkEntry(t_net, show="*"); nt_tok.pack(fill="x", padx=10)
        ctk.CTkLabel(t_net, text="Site ID (opcjonalnie, jeśli aktualizujesz istniejącą stronę):").pack(anchor="w", padx=10, pady=(8, 2))
        nt_site = ctk.CTkEntry(t_net); nt_site.pack(fill="x", padx=10)
        nt_res = ctk.CTkEntry(t_net, placeholder_text="Tutaj pojawi się publiczny link HTTPS..."); nt_res.pack(fill="x", padx=10, pady=10)
        def pub_netlify():
            try:
                url = deploy.deploy_to_netlify(self.current_pid, nt_tok.get(), nt_site.get())
                nt_res.delete(0, "end"); nt_res.insert(0, url)
                messagebox.showinfo("Opublikowano!", f"Strona dostępna pod adresem:\n{url}")
            except Exception as e: messagebox.showerror("Błąd Netlify", str(e))
        ctk.CTkButton(t_net, text="🚀 Opublikuj na Netlify", fg_color="#0d9488", command=pub_netlify).pack(pady=6)

        fh = ctk.CTkEntry(t_ftp, placeholder_text="Host FTP (np. ftp.twojadomena.pl)"); fh.pack(fill="x", padx=10, pady=4)
        fu = ctk.CTkEntry(t_ftp, placeholder_text="Użytkownik FTP"); fu.pack(fill="x", padx=10, pady=4)
        fp = ctk.CTkEntry(t_ftp, placeholder_text="Hasło FTP", show="*"); fp.pack(fill="x", padx=10, pady=4)
        fd = ctk.CTkEntry(t_ftp, placeholder_text="Katalog zdalny (np. /htdocs lub /public_html)"); fd.insert(0, "/htdocs"); fd.pack(fill="x", padx=10, pady=4)
        def pub_ftp():
            try:
                deploy.deploy_to_ftp(self.current_pid, fh.get(), fu.get(), fp.get(), fd.get())
                messagebox.showinfo("FTP Sukces", "Wszystkie pliki projektu wysłane na hosting!")
            except Exception as e: messagebox.showerror("Błąd FTP", str(e))
        ctk.CTkButton(t_ftp, text="📤 Wyślij pliki na hosting FTP", command=pub_ftp).pack(pady=8)

    def open_settings_window(self):
        w = ctk.CTkToplevel(self); w.title("🎨 Kreator Motywów, Ikona, Nazwy i Silnik"); w.geometry("680x720"); w.grab_set()
        tabs = ctk.CTkTabview(w); tabs.pack(fill="both", expand=True, padx=12, pady=12)
        t_thm, t_lbl, t_eng, t_oll, t_app = tabs.add("🎨 Kreator Theme"), tabs.add("🏷️ Ikona i Nazwy"), tabs.add("⚙️ Silnik AI"), tabs.add("🦙 Ollama"), tabs.add("🖥️ Aplikacje AI")
        c = load_config()
        cols_state = {"c_bg": c.get("c_bg", "#111827"), "c_btn": c.get("c_btn", "#2563eb"), "c_chat": c.get("c_chat", "#0f172a"), "c_editor": c.get("c_editor", "#090d16"), "c_topbar": c.get("c_topbar", "#1e293b")}
        btn_cols = dict(c.get("btn_colors", {})); bg_img_var = ctk.StringVar(value=c.get("bg_image", ""))
        def pick_col(key, btn_widget):
            res = colorchooser.askcolor(color=cols_state[key])
            if res[1]: cols_state[key] = res[1]; btn_widget.configure(fg_color=res[1], text=f"{key}: {res[1]}")
        ctk.CTkLabel(t_thm, text="Tryb 1/2 (Globalny): Kolor tła i przycisków:").pack(anchor="w", padx=10, pady=(6, 2))
        b1 = ctk.CTkButton(t_thm, text=f"1. Tło: {cols_state['c_bg']}", fg_color=cols_state["c_bg"], command=lambda: pick_col("c_bg", b1)); b1.pack(fill="x", padx=10, pady=3)
        b2 = ctk.CTkButton(t_thm, text=f"2. Przyciski: {cols_state['c_btn']}", fg_color=cols_state["c_btn"], command=lambda: pick_col("c_btn", b2)); b2.pack(fill="x", padx=10, pady=3)
        ctk.CTkButton(t_thm, text="🖼️ Zdjęcie na tło", command=lambda: bg_img_var.set(filedialog.askopenfilename(filetypes=[("Obrazy", "*.png;*.jpg")]) or bg_img_var.get())).pack(fill="x", padx=10, pady=4)
        ctk.CTkEntry(t_thm, textvariable=bg_img_var).pack(fill="x", padx=10, pady=2)
        b3 = ctk.CTkButton(t_thm, text=f"3. Czat: {cols_state['c_chat']}", fg_color=cols_state["c_chat"], command=lambda: pick_col("c_chat", b3)); b3.pack(fill="x", padx=10, pady=2)
        b4 = ctk.CTkButton(t_thm, text=f"4. Edytor: {cols_state['c_editor']}", fg_color=cols_state["c_editor"], command=lambda: pick_col("c_editor", b4)); b4.pack(fill="x", padx=10, pady=2)
        b5 = ctk.CTkButton(t_thm, text=f"5. Pasek górny: {cols_state['c_topbar']}", fg_color=cols_state["c_topbar"], command=lambda: pick_col("c_topbar", b5)); b5.pack(fill="x", padx=10, pady=2)
        sel_btn_var = ctk.StringVar(value="send"); ctk.CTkOptionMenu(t_thm, variable=sel_btn_var, values=list(self.buttons_registry.keys())).pack(fill="x", padx=10, pady=(8, 2))
        ctk.CTkButton(t_thm, text="🎨 Kolor dla wybranego przycisku", command=lambda: (res := colorchooser.askcolor()) and res[1] and btn_cols.update({sel_btn_var.get(): res[1]})).pack(fill="x", padx=10, pady=3)
        title_e = ctk.CTkEntry(t_lbl); title_e.insert(0, c.get("app_title", "")); title_e.pack(fill="x", padx=10, pady=6)
        icon_var = ctk.StringVar(value=c.get("app_icon", ""))
        ctk.CTkButton(t_lbl, text="🖼️ Ikona aplikacji (.ico / .png)", command=lambda: icon_var.set(filedialog.askopenfilename() or icon_var.get())).pack(fill="x", padx=10, pady=4)
        ctk.CTkEntry(t_lbl, textvariable=icon_var).pack(fill="x", padx=10)
        lbl_entries = {}
        for k, v in c.get("btn_labels", {}).items():
            e = ctk.CTkEntry(t_lbl); e.insert(0, v); e.pack(fill="x", padx=10, pady=2); lbl_entries[k] = e
        f = {}
        for lbl, k in [("Adres Ollamy:", "ollama_url"), ("Token GitHub (ghp_...):", "github_token"), ("Adres MAC serwera (Wake-on-LAN):", "server_mac"), ("Adres rozgłoszeniowy WoL (np. 192.168.1.255):", "server_broadcast"), ("Podpis:", "user_name"), ("Czcionka czatu:", "font_size"), ("Temperatura:", "temperature"), ("Kontekst (num_ctx):", "num_ctx")]:
            ctk.CTkLabel(t_eng, text=lbl).pack(anchor="w", padx=10, pady=(2, 0))
            e = ctk.CTkEntry(t_eng); e.insert(0, str(c.get(k, ""))); e.pack(fill="x", padx=10); f[k] = e
        sp = ctk.CTkTextbox(t_eng, height=60); sp.insert("1.0", c.get("custom_system_prompt", "")); sp.pack(fill="x", padx=10, pady=4)
        pe = ctk.CTkEntry(t_oll, placeholder_text="qwen3-coder:30b"); pe.pack(fill="x", padx=10, pady=10)
        ps = ctk.CTkLabel(t_oll, text="", text_color="#facc15"); ps.pack(anchor="w", padx=10)
        ctk.CTkButton(t_oll, text="⬇ Pobierz model", command=lambda: (ps.configure(text="⏳ Pobieranie..."), threading.Thread(target=lambda: (engine.pull_ollama_model(pe.get()), self.after(0, lambda: (ps.configure(text="✅ Pobrano!"), self.refresh_models()))), daemon=True).start())).pack(anchor="w", padx=10, pady=4)
        dv = ctk.StringVar(value=self.model_var.get()); ctk.CTkOptionMenu(t_oll, variable=dv, values=self.model_menu.cget("values")).pack(fill="x", padx=10, pady=(12, 4))
        ctk.CTkButton(t_oll, text="🗑️ Usuń model", fg_color="#b91c1c", command=lambda: (engine.delete_ollama_model(dv.get()), self.refresh_models())).pack(anchor="w", padx=10, pady=4)
        ab = ctk.CTkTextbox(t_app, height=280); ab.pack(fill="both", expand=True, padx=10, pady=8); ab.insert("1.0", "\n".join(c.get("allowed_apps", [])))
        ctk.CTkButton(t_app, text="➕ Dodaj aplikację (.exe)", command=lambda: ab.insert("end", "\n" + (filedialog.askopenfilename() or ""))).pack(anchor="w", padx=10, pady=4)
        def save_all():
            d = {k: e.get().strip() for k, e in f.items()}; d.update(cols_state); d["bg_image"] = bg_img_var.get().strip(); d["btn_colors"] = btn_cols
            d["app_title"] = title_e.get().strip() or "⚡ AI Studio"; d["app_icon"] = icon_var.get().strip()
            d["btn_labels"] = {k: e.get().strip() for k, e in lbl_entries.items()}
            d["custom_system_prompt"] = sp.get("1.0", "end-1c").strip(); d["allowed_apps"] = [x.strip() for x in ab.get("1.0", "end-1c").splitlines() if x.strip()]
            self.cfg = save_config(d); self.apply_custom_theme(); self.refresh_models(); w.destroy()
        ctk.CTkButton(t_eng, text="❄️ Hibernuj ten komputer teraz (shutdown /h)", fg_color="#0369a1", command=lambda: deploy.hibernate_local_or_remote()).pack(fill="x", padx=10, pady=4)
        ctk.CTkButton(w, text="💾 Zapisz i zastosuj wszystko", height=36, command=save_all).pack(pady=8)

if __name__ == "__main__":
    AIStudioApp().mainloop()
