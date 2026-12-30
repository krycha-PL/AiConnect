import os, sys, shutil, threading, subprocess
from pathlib import Path
from tkinter import filedialog, messagebox, colorchooser
from PIL import Image, ImageTk
import customtkinter as ctk
from config import WORKSPACES_DIR, load_config, save_config
import engine, deploy, power_and_hooks, gui_agent, game_studio, notifications, council, night_queue, mobile_server, voice

class AIStudioApp(ctk.CTk):
    def __init__(self):
        super().__init__()
        self.cfg = load_config()
        ctk.set_appearance_mode(self.cfg.get("appearance_mode", "Dark"))
        ctk.set_default_color_theme(self.cfg.get("color_theme", "blue"))
        self.title(self.cfg.get("app_title", "⚡ AI Studio"))
        self.after(50, lambda: self.state("zoomed"))
        self._ensure_desktop_shortcut()
        self._apply_window_icon()
        self.current_pid, self.projects_map, self.git_commits = None, {}, []
        self.buttons_registry, self.bg_photo = {}, None
        self._build_ui()
        self.apply_custom_theme()
        self.refresh_models()
        self.refresh_projects()

    def _ensure_desktop_shortcut(self):
        try:
            lnk = Path.home() / "Desktop" / "AI Studio.lnk"
            if not lnk.exists():
                target = sys.executable if getattr(sys, "frozen", False) else str(Path(r"C:\AI_System\AI_Studio_Native.bat"))
                wdir = str(Path(target).parent)
                ps = f'$ws=New-Object -ComObject WScript.Shell;$s=$ws.CreateShortcut("{lnk}");$s.TargetPath="{target}";$s.WorkingDirectory="{wdir}";$s.IconLocation="{target},0";$s.Save()'
                subprocess.run(["powershell", "-NoProfile", "-Command", ps], capture_output=True)
        except Exception: pass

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
        self.top_bar = ctk.CTkFrame(self, height=48, corner_radius=0); self.top_bar.pack(fill="x")
        self.status_lbl = ctk.CTkLabel(self.top_bar, text="⏳ Ollama...", font=ctk.CTkFont(size=12, weight="bold")); self.status_lbl.pack(side="left", padx=10)
        self.proj_var = ctk.StringVar()
        self.proj_menu = ctk.CTkOptionMenu(self.top_bar, variable=self.proj_var, values=["Brak"], command=self.on_select_project, width=155); self.proj_menu.pack(side="left", padx=3)
        self.buttons_registry["new_proj"] = ctk.CTkButton(self.top_bar, text="+ Projekt", width=75, command=self.new_project); self.buttons_registry["new_proj"].pack(side="left", padx=2)
        self.model_var = ctk.StringVar()
        self.model_menu = ctk.CTkOptionMenu(self.top_bar, variable=self.model_var, values=["Brak modeli"], width=180); self.model_menu.pack(side="left", padx=3)
        self.buttons_registry["refresh"] = ctk.CTkButton(self.top_bar, text="🔄", width=34, command=self.refresh_models); self.buttons_registry["refresh"].pack(side="left", padx=2)
        self.lang_var = ctk.StringVar(value="Auto")
        ctk.CTkOptionMenu(self.top_bar, variable=self.lang_var, values=["Auto", "Polski", "Angielski", "Amerykanski", "Niemiecki", "Hiszpanski"], width=105).pack(side="left", padx=3)
        self.net_var = ctk.BooleanVar(value=False); ctk.CTkCheckBox(self.top_bar, text="🌐 Sieć", variable=self.net_var, width=60).pack(side="left", padx=3)
        self.buttons_registry["build"] = ctk.CTkButton(self.top_bar, text=lbls.get("build", "🔨 Build"), width=75, command=self.run_build); self.buttons_registry["build"].pack(side="left", padx=2)
        self.git_var = ctk.StringVar(value="🕒 Wersje (0)")
        self.git_menu = ctk.CTkOptionMenu(self.top_bar, variable=self.git_var, values=["🕒 Wersje (0)"], command=self.on_restore_git, width=150); self.git_menu.pack(side="left", padx=3)
        self.buttons_registry["zip"] = ctk.CTkButton(self.top_bar, text="⬇ ZIP", width=55, command=self.export_zip); self.buttons_registry["zip"].pack(side="left", padx=2)
        self.awake_var = ctk.StringVar(value="⏳ 15 min")
        power_and_hooks.set_keep_awake(15)
        self.awake_menu = ctk.CTkOptionMenu(self.top_bar, variable=self.awake_var, values=["15 min", "30 min", "1 h", "12 h", "24 h", "Custom", "Stop"], command=self.on_set_awake, width=130)
        self.awake_menu.pack(side="right", padx=4)
        self.buttons_registry["wol"] = ctk.CTkButton(self.top_bar, text="⚡ Wybudź", width=80, fg_color="#d97706", command=self.wake_server_action); self.buttons_registry["wol"].pack(side="right", padx=10)

        # Główny system zakładek (zero wyskakujących okienek!)
        self.main_tabs = ctk.CTkTabview(self)
        self.main_tabs.pack(fill="both", expand=True, padx=8, pady=(2, 8))

        self.tab_studio = self.main_tabs.add("💬 Studio & Kod")
        self.tab_games = self.main_tabs.add("🎮 Gry & Animacje")
        self.tab_audit = self.main_tabs.add("🔍 Audyt Kodu")
        self.tab_gui = self.main_tabs.add("🖱️ Agent GUI")
        self.tab_suite = self.main_tabs.add("🧠 AI Suite")
        self.tab_pub = self.main_tabs.add("🚀 GitHub & Hosting")
        self.tab_self = self.main_tabs.add("🧬 Self-Edycja")
        self.tab_set = self.main_tabs.add("🎨 Ustawienia & Webhooki")

        self._build_studio_tab()
        self._build_games_tab()
        self._build_audit_tab()
        self._build_gui_agent_tab()
        self._build_suite_tab()
        self._build_publish_tab()
        self._build_self_edit_tab()
        self._build_settings_tab()

    def _build_studio_tab(self):
        lbls = self.cfg.get("btn_labels", {})
        self.tab_studio.grid_columnconfigure(0, weight=12); self.tab_studio.grid_columnconfigure(1, weight=10); self.tab_studio.grid_rowconfigure(0, weight=1)
        self.chat_frame = ctk.CTkFrame(self.tab_studio); self.chat_frame.grid(row=0, column=0, sticky="nsew", padx=(0, 6), pady=4)
        self.chat_box = ctk.CTkTextbox(self.chat_frame, font=ctk.CTkFont(family="Segoe UI", size=int(self.cfg.get("font_size", 13))), wrap="word", state="disabled"); self.chat_box.pack(fill="both", expand=True, padx=8, pady=(8, 6))
        self.ghost_frame = ctk.CTkFrame(self.chat_frame, fg_color="#111827", border_width=1, border_color="#374151")
        self.ghost_lbl = ctk.CTkLabel(self.ghost_frame, text="", text_color="#9ca3af", font=ctk.CTkFont(family="Consolas", size=12), justify="left")
        self.ghost_lbl.pack(anchor="w", padx=10, pady=4)
        ib = ctk.CTkFrame(self.chat_frame, fg_color="transparent"); ib.pack(fill="x", padx=8, pady=(0, 8))
        self.buttons_registry["upload"] = ctk.CTkButton(ib, text="📎 Wgraj", width=75, command=self.upload_file); self.buttons_registry["upload"].pack(side="left", padx=(0, 4))
        self.buttons_registry["mic"] = ctk.CTkButton(ib, text="🎤", width=36, command=self.voice_input_action); self.buttons_registry["mic"].pack(side="left", padx=(0, 6))
        self.msg_entry = ctk.CTkEntry(ib, placeholder_text="Napisz polecenie, kod lub wygeneruj plik...", height=38); self.msg_entry.pack(side="left", fill="x", expand=True, padx=(0, 6)); self.msg_entry.bind("<Return>", lambda e: self.send_message()); self.msg_entry.bind("<KeyRelease>", self._on_chat_type)
        self.send_btn = ctk.CTkButton(ib, text=lbls.get("send", "WYŚLIJ"), width=95, height=38, command=self.send_message); self.send_btn.pack(side="right"); self.buttons_registry["send"] = self.send_btn

        self.ed_frame = ctk.CTkFrame(self.tab_studio); self.ed_frame.grid(row=0, column=1, sticky="nsew", padx=(6, 0), pady=4)
        et = ctk.CTkFrame(self.ed_frame, fg_color="transparent"); et.pack(fill="x", padx=8, pady=(8, 6))
        self.file_var = ctk.StringVar(value="-- Wybierz plik --")
        self.file_menu = ctk.CTkOptionMenu(et, variable=self.file_var, values=["-- Wybierz plik --"], command=self.load_editor_file, width=190); self.file_menu.pack(side="left", fill="x", expand=True, padx=(0, 4))
        self.buttons_registry["repo"] = ctk.CTkButton(et, text="📂+ Repo", width=70, command=self.import_repo_folder); self.buttons_registry["repo"].pack(side="left", padx=2)
        self.buttons_registry["folder"] = ctk.CTkButton(et, text="📁+", width=38, command=self.create_folder); self.buttons_registry["folder"].pack(side="left", padx=2)
        self.buttons_registry["file"] = ctk.CTkButton(et, text="📄+", width=38, command=self.create_file); self.buttons_registry["file"].pack(side="left", padx=2)
        self.buttons_registry["save"] = ctk.CTkButton(et, text="💾 Zapisz", width=72, command=self.save_editor_file); self.buttons_registry["save"].pack(side="left", padx=2)
        self.buttons_registry["download"] = ctk.CTkButton(et, text="⬇", width=36, command=self.export_single_file); self.buttons_registry["download"].pack(side="left", padx=2)
        self.code_editor = ctk.CTkTextbox(self.ed_frame, font=ctk.CTkFont(family="Consolas", size=int(self.cfg.get("editor_font_size", 13))), wrap="none"); self.code_editor.pack(fill="both", expand=True, padx=8, pady=(0, 8))

    def _build_games_tab(self):
        f = self.tab_games
        mv = ctk.StringVar(value="python (Okno Desktopowe / Eksport .EXE)")
        ctk.CTkOptionMenu(f, variable=mv, values=["python (Okno Desktopowe / Eksport .EXE)", "html5 (Przeglądarka / WhatsApp / Netlify)"]).pack(fill="x", padx=20, pady=8)
        hb = ctk.CTkTextbox(f); hb.pack(fill="both", expand=True, padx=20, pady=6)
        hb.insert("1.0", "🎮 Opisz grę lub animację (np. 'Zrób minigrę kasyno'), a otworzy się od razu w okienku!\n")
        inp = ctk.CTkEntry(f, placeholder_text="Co stworzyć lub dodać do gry/animacji...", height=36); inp.pack(fill="x", padx=20, pady=6)
        row = ctk.CTkFrame(f, fg_color="transparent"); row.pack(fill="x", padx=20, pady=8)
        gb = ctk.CTkButton(row, text="▶ Generuj / Aktualizuj na żywo", fg_color="#16a34a", height=36); gb.pack(side="left", expand=True, padx=4)
        def do_g():
            pr, mod = inp.get().strip(), self.model_var.get()
            if not pr or mod == "Brak połączenia": return
            m = "python" if mv.get().startswith("python") else "html5"
            inp.delete(0, "end"); gb.configure(state="disabled", text="⏳ Tworzę grę...")
            threading.Thread(target=lambda: self.after(0, lambda: _g_done(pr, mod, m)), daemon=True).start()
        def _g_done(pr, mod, m):
            try: res = game_studio.generate_or_update_game(self.current_pid, pr, mod, m); hb.insert("end", f"\n✅ {res}\n"); self.refresh_workspace()
            except Exception as e: messagebox.showerror("Błąd", str(e))
            finally: gb.configure(state="normal", text="▶ Generuj / Aktualizuj na żywo")
        gb.configure(command=do_g); inp.bind("<Return>", lambda e: do_g())
        ctk.CTkButton(row, text="📦 Eksportuj Grę (.EXE / .HTML)", height=36, command=lambda: messagebox.showinfo("Wyeksportowano", game_studio.export_game_executable(self.current_pid, "python" if mv.get().startswith("python") else "html5"))).pack(side="right", expand=True, padx=4)

    def _build_audit_tab(self):
        f = self.tab_audit
        lv = ctk.StringVar(value="1: Składnia i biblioteki"); ctk.CTkOptionMenu(f, variable=lv, values=["1: Składnia i biblioteki","2: Całe wyrażenia i logika","3: Działanie + zgodność z promptem"]).pack(fill="x", padx=20, pady=8)
        sc = ctk.StringVar(value="Cały projekt"); ctk.CTkOptionMenu(f, variable=sc, values=["Cały projekt","Tylko plik z edytora"]).pack(fill="x", padx=20, pady=4)
        pr = ctk.CTkEntry(f, placeholder_text="Prompt celu (dla poziomu 3)..."); pr.pack(fill="x", padx=20, pady=6)
        rb = ctk.CTkTextbox(f); rb.pack(fill="both", expand=True, padx=20, pady=6)
        def run():
            rb.delete("1.0", "end"); rb.insert("1.0", "⏳ Świeża sesja AI analizuje projekt...")
            def work():
                try:
                    s, up = engine.run_code_audit(self.current_pid, int(lv.get()[0]), self.model_var.get(), self.file_var.get() if sc.get()!="Cały projekt" else "", pr.get())
                    self.after(0, lambda: (rb.delete("1.0","end"), rb.insert("1.0", f"✅ Poprawiono: {', '.join(up)}\n\n{s}" if up else f"ℹ️ Brak poprawek.\n\n{s}"), self.refresh_workspace(), self.load_editor_file(self.file_var.get())))
                except Exception as e: self.after(0, lambda: messagebox.showerror("Błąd", str(e)))
            threading.Thread(target=work, daemon=True).start()
        ctk.CTkButton(f, text="🚀 Uruchom audyt i zapisz wersję z ptaszkiem ✅", height=36, command=run).pack(pady=10)

    def _build_gui_agent_tab(self):
        f = self.tab_gui
        apps = load_config().get("allowed_apps", [])
        av = ctk.StringVar(value=apps[0] if apps else "Aktywne okno na ekranie")
        ctk.CTkOptionMenu(f, variable=av, values=apps + ["Aktywne okno na ekranie"]).pack(fill="x", padx=20, pady=8)
        te = ctk.CTkEntry(f, placeholder_text="Opisz co AI ma kliknąć/wpisać w programie (MCreator, Blockbench, Git Gui)..."); te.pack(fill="x", padx=20, pady=6)
        lb = ctk.CTkTextbox(f); lb.pack(fill="both", expand=True, padx=20, pady=6)
        def run_g():
            exe = "" if av.get().startswith("Aktywne") else av.get()
            lb.delete("1.0","end"); lb.insert("1.0","⏳ Agent GUI działa...\n")
            threading.Thread(target=lambda: self.after(0, lambda: (lb.insert("end", gui_agent.execute_gui_task(self.current_pid, exe, te.get(), self.model_var.get())), self.refresh_workspace())), daemon=True).start()
        ctk.CTkButton(f, text="▶ Uruchom Agenta GUI", fg_color="#0284c7", height=36, command=run_g).pack(pady=8)

    def _build_suite_tab(self):
        sub = ctk.CTkTabview(self.tab_suite); sub.pack(fill="both", expand=True, padx=10, pady=6)
        t_c, t_n, t_m = sub.add("🏛️ Rada Ekspertów"), sub.add("🌙 Kolejka na Noc"), sub.add("📱 Pilot Mobilny")
        ct = ctk.CTkEntry(t_c, placeholder_text="Złożone zadanie dla Rady..."); ct.pack(fill="x", padx=15, pady=8)
        co = ctk.CTkTextbox(t_c); co.pack(fill="both", expand=True, padx=15, pady=6)
        ctk.CTkButton(t_c, text="🚀 Uruchom Radę", command=lambda: (co.delete("1.0","end"), co.insert("1.0","⏳ Obrady Rady..."), threading.Thread(target=lambda: self.after(0, lambda: (co.delete("1.0","end"), co.insert("1.0", council.run_council_pipeline(self.current_pid, ct.get(), self.model_var.get(), self.model_var.get(), self.model_var.get())), self.refresh_workspace())), daemon=True).start())).pack(pady=6)

        qb = ctk.CTkTextbox(t_n); qb.pack(fill="both", expand=True, padx=15, pady=8)
        hv = ctk.BooleanVar(value=True); ctk.CTkCheckBox(t_n, text="❄️ Hibernuj komputer po wykonaniu zadań", variable=hv).pack(anchor="w", padx=15)
        qs = ctk.CTkLabel(t_n, text="Status: Gotowy"); qs.pack(anchor="w", padx=15)
        ctk.CTkButton(t_n, text="🌙 Start Kolejki Nocnej", fg_color="#15803d", command=lambda: night_queue.start_night_batch(self.current_pid, [x.strip() for x in qb.get("1.0","end-1c").splitlines() if x.strip()], self.model_var.get(), hv.get(), lambda s: self.after(0, lambda: qs.configure(text=s)))).pack(pady=8)
        ctk.CTkButton(t_m, text="📱 Włącz Pilota Mobilnego na telefon (Port 8090 po Tailscale)", height=40, command=lambda: (mobile_server.start_mobile_bridge(8090), messagebox.showinfo("Mobile", "Pilot działa na porcie 8090!"))).pack(pady=30)

    def _build_publish_tab(self):
        sub = ctk.CTkTabview(self.tab_pub); sub.pack(fill="both", expand=True, padx=10, pady=6)
        t_g, t_n, t_f = sub.add("🐙 GitHub Repozytoria"), sub.add("🌐 Netlify WWW"), sub.add("📡 Hosting FTP")
        u = ctk.CTkEntry(t_g, placeholder_text="https://github.com"); u.pack(fill="x", padx=20, pady=8)
        nr = ctk.CTkEntry(t_g, placeholder_text="Lub nazwa nowego repozytorium do utworzenia..."); nr.pack(fill="x", padx=20, pady=6)
        ctk.CTkButton(t_g, text="✨ Utwórz nowe repo na GitHub i wyślij projekt", fg_color="#15803d", command=lambda: messagebox.showinfo("GitHub", deploy.github_create_repo(nr.get(), True))).pack(pady=6)
        ctk.CTkButton(t_g, text="⬆ Wyślij aktualny projekt na podpięte repo (Push)", command=lambda: (deploy.github_push_verified_version(self.current_pid, u.get()), messagebox.showinfo("GitHub", "Wysłano!"))).pack(pady=6)
        nt = ctk.CTkEntry(t_n, placeholder_text="Netlify Token", show="*"); nt.pack(fill="x", padx=20, pady=8)
        ns = ctk.CTkEntry(t_n, placeholder_text="Site ID (opcjonalnie)"); ns.pack(fill="x", padx=20, pady=6)
        ctk.CTkButton(t_n, text="🚀 Opublikuj na Netlify", fg_color="#0d9488", command=lambda: messagebox.showinfo("Link", deploy.deploy_to_netlify(self.current_pid, nt.get(), ns.get()))).pack(pady=10)
        fh = ctk.CTkEntry(t_f, placeholder_text="Host FTP"); fh.pack(fill="x", padx=20, pady=4)
        fu = ctk.CTkEntry(t_f, placeholder_text="Użytkownik"); fu.pack(fill="x", padx=20, pady=4)
        fp = ctk.CTkEntry(t_f, placeholder_text="Hasło", show="*"); fp.pack(fill="x", padx=20, pady=4)
        ctk.CTkButton(t_f, text="📤 Wyślij na FTP", command=lambda: (deploy.deploy_to_ftp(self.current_pid, fh.get(), fu.get(), fp.get()), messagebox.showinfo("FTP", "Wysłano!"))).pack(pady=8)

    def _build_self_edit_tab(self):
        f = self.tab_self
        top = ctk.CTkFrame(f, fg_color="transparent"); top.pack(fill="x", padx=12, pady=4)
        fv = ctk.StringVar(value="app_gui.py")
        ctk.CTkOptionMenu(top, variable=fv, values=["app_gui.py", "engine.py", "config.py", "notifications.py", "game_studio.py"], command=lambda fn: load_s(fn), width=160).pack(side="left", padx=4)
        vv = ctk.StringVar(value="🕒 Kontrola wersji (0)"); vm = ctk.CTkOptionMenu(top, variable=vv, values=["🕒 Kontrola wersji (0)"], width=250); vm.pack(side="left", padx=4)
        def ref_g():
            r = subprocess.run(["git", "log", "--pretty=format:%h|%ad|%s", "--date=format:%Y-%m-%d %H:%M", "-n", "25"], cwd=r"C:\AI_System\native_app", capture_output=True, text=True)
            it = [f"[{l.split('|')[0]}] {l.split('|')[1]} | {l.split('|',2)[2][:25]}" for l in r.stdout.splitlines() if len(l.split('|'))==3]
            vm.configure(values=it or ["🕒 Kontrola wersji (0)"]); vv.set(f"🕒 Kontrola wersji ({len(it)})")
        vm.configure(command=lambda lbl: ("[" in lbl and messagebox.askyesno("Git", "Przywrócić?") and (subprocess.run(["git","checkout",lbl.split("[")[1].split("]")[0],"--","."], cwd=r"C:\AI_System\native_app"), load_s(fv.get()))))
        ctk.CTkButton(top, text="💾 Zapisz", width=80, command=lambda: (engine.git_commit(Path(r"C:\AI_System\native_app"), f"Edycja {fv.get()}"), (Path(r"C:\AI_System\native_app")/fv.get()).write_text(ed.get("1.0","end-1c"), encoding="utf-8"), ref_g())).pack(side="left", padx=4)
        ctk.CTkButton(top, text="🔄 Restartuj aplikację", fg_color="#15803d", command=lambda: (self.destroy(), os.execl(sys.executable, sys.executable, *sys.argv))).pack(side="right", padx=4)
        ed = ctk.CTkTextbox(f, font=ctk.CTkFont(family="Consolas", size=12), wrap="none"); ed.pack(fill="both", expand=True, padx=12, pady=4)
        tf = ctk.CTkFrame(f); tf.pack(fill="x", padx=12, pady=4)
        to = ctk.CTkTextbox(tf, height=90, font=ctk.CTkFont(family="Consolas", size=11), fg_color="#050806", text_color="#4ade80"); to.pack(fill="x", padx=6, pady=4)
        tc = ctk.CTkEntry(tf, placeholder_text="Terminal (np. git status, pip list)..."); tc.pack(side="left", fill="x", expand=True, padx=6, pady=4)
        def run_t():
            cmd = tc.get().strip()
            if cmd: tc.delete(0,"end"); to.insert("end", f"\n> {cmd}\n"); threading.Thread(target=lambda: self.after(0, lambda: (to.insert("end", subprocess.run(cmd, cwd=r"C:\AI_System\native_app", shell=True, capture_output=True, text=True).stdout + "\n"), to.see("end"))), daemon=True).start()
        tc.bind("<Return>", lambda e: run_t()); ctk.CTkButton(tf, text="▶", width=50, command=run_t).pack(side="right", padx=6)
        def load_s(fn):
            t = Path(r"C:\AI_System\native_app") / fn; ed.delete("1.0", "end")
            if t.exists(): ed.insert("1.0", t.read_text(encoding="utf-8"))
        load_s("app_gui.py"); ref_g()

    def _build_settings_tab(self):
        sub = ctk.CTkTabview(self.tab_set); sub.pack(fill="both", expand=True, padx=10, pady=6)
        t_whk, t_thm, t_eng, t_oll, t_app = sub.add("🔔 Webhooki (Discord/WhatsApp)"), sub.add("🎨 Theme & Ikona"), sub.add("⚙️ Silnik & WoL"), sub.add("🦙 Ollama"), sub.add("🖥️ Aplikacje AI")
        c = load_config()
        top_wh = ctk.CTkFrame(t_whk, fg_color="transparent")
        top_wh.pack(fill="x", padx=15, pady=6)
        wh_type_var = ctk.StringVar(value="Discord")
        ctk.CTkSegmentedButton(top_wh, values=["Discord", "WhatsApp"], variable=wh_type_var, command=lambda v: (add_form.pack_forget(), render_wh_list())).pack(side="left", padx=4)

        editing_idx = [None]
        add_form = ctk.CTkScrollableFrame(t_whk, height=340, border_width=1, border_color="#26d935")
        form_name = ctk.CTkEntry(add_form, placeholder_text="Nazwa kanału (np. Discord Projektu / WhatsApp)")
        form_f1 = ctk.CTkEntry(add_form, placeholder_text="Discord Webhook URL")
        form_f2 = ctk.CTkEntry(add_form, placeholder_text="WhatsApp CallMeBot API Key")

        proj_names = list(self.projects_map.keys()) or ["Mój Projekt"]
        opt_notify_var = ctk.BooleanVar(value=True)
        opt_notify_proj = ctk.StringVar(value=proj_names[0])
        opt_chat_var = ctk.BooleanVar(value=True)
        opt_chat_proj = ctk.StringVar(value=proj_names[0])
        opt_user_inst = ctk.BooleanVar(value=False)

        temp_cmd_map = {}
        cmd_btn_var = ctk.StringVar(value="build")
        cmd_txt_entry = ctk.CTkEntry(add_form, placeholder_text="Wpisz komendę (np. /build, /gra, /audyt)...")
        cmd_list_lbl = ctk.CTkLabel(add_form, text="Przypisane komendy: brak", text_color="#9ca3af")

        def add_cmd_binding():
            c_str = cmd_txt_entry.get().strip()
            if not c_str: return
            if not c_str.startswith("/"): c_str = "/" + c_str
            temp_cmd_map[c_str] = cmd_btn_var.get()
            cmd_txt_entry.delete(0, "end")
            cmd_list_lbl.configure(text="Przypisane komendy: " + ", ".join([f"{k} -> [{v}]" for k, v in temp_cmd_map.items()]))

        def save_new_wh():
            t = wh_type_var.get()
            name_val = form_name.get().strip()
            f1_val = form_f1.get().strip()
            f2_val = form_f2.get().strip()
            if not name_val:
                return messagebox.showwarning("Błąd", "Podaj nazwę kanału!")
            if t == "Discord":
                if not (f1_val.startswith("https://discord.com") or f1_val.startswith("https://discordapp.com")) or len(f1_val) < 65:
                    return messagebox.showwarning("Błąd", "Wklej pełny link Discord Webhook!")
                item = {"type": "Discord", "name": name_val, "url": f1_val}
            else:
                digits = "".join(ch for ch in f1_val if ch.isdigit())
                if not (11 <= len(digits) <= 15) or len(f2_val) < 6:
                    return messagebox.showwarning("Błąd", "Podaj numer z kierunkowym (11-15 cyfr) i klucz API (min. 6 znaków)!")
                item = {"type": "WhatsApp", "name": name_val, "phone": digits, "apikey": f2_val}

            item.update({
                "enabled": True,
                "notify_done": opt_notify_var.get(),
                "notify_project": self.projects_map.get(opt_notify_proj.get(), self.current_pid),
                "ai_chat": opt_chat_var.get(),
                "chat_project": self.projects_map.get(opt_chat_proj.get(), self.current_pid),
                "separate_instances": opt_user_inst.get(),
                "cmd_map": dict(temp_cmd_map)
            })
            lst = list(load_config().get("webhooks", []))
            if editing_idx[0] is not None and 0 <= editing_idx[0] < len(lst):
                lst[editing_idx[0]] = item
            else:
                lst.append(item)
            editing_idx[0] = None
            save_config({"webhooks": lst})
            add_form.pack_forget()
            render_wh_list()

        def open_wh_form(edit_index=None):
            if add_form.winfo_ismapped() and editing_idx[0] == edit_index:
                add_form.pack_forget(); editing_idx[0] = None; return
            editing_idx[0] = edit_index
            for ch in add_form.winfo_children(): ch.pack_forget()
            temp_cmd_map.clear()
            form_name.delete(0, "end"); form_f1.delete(0, "end"); form_f2.delete(0, "end")
            if edit_index is not None:
                ex = load_config().get("webhooks", [])[edit_index]
                form_name.insert(0, ex.get("name", ""))
                if ex.get("type") == "Discord": form_f1.insert(0, ex.get("url", ""))
                else: form_f1.insert(0, ex.get("phone", "")); form_f2.insert(0, ex.get("apikey", ""))
                opt_notify_var.set(ex.get("notify_done", True))
                opt_chat_var.set(ex.get("ai_chat", True))
                opt_user_inst.set(ex.get("separate_instances", False))
                inv_map = {v: k for k, v in self.projects_map.items()}
                if ex.get("notify_project") in inv_map: opt_notify_proj.set(inv_map[ex["notify_project"]])
                if ex.get("chat_project") in inv_map: opt_chat_proj.set(inv_map[ex["chat_project"]])
                temp_cmd_map.update(ex.get("cmd_map", {}))
            cmd_list_lbl.configure(text="Przypisane komendy: " + (", ".join([f"{k} -> [{v}]" for k, v in temp_cmd_map.items()]) if temp_cmd_map else "brak"))
            p_vals = list(self.projects_map.keys()) or ["Mój Projekt"]

            form_name.pack(fill="x", padx=10, pady=4)
            if wh_type_var.get() == "Discord":
                form_f1.configure(placeholder_text="Discord Webhook URL (https://discord.com...)")
                form_f1.pack(fill="x", padx=10, pady=4)
            else:
                form_f1.configure(placeholder_text="Numer telefonu z kierunkowym (np. 48500123456)")
                form_f2.configure(placeholder_text="Klucz API CallMeBot")
                form_f1.pack(fill="x", padx=10, pady=4); form_f2.pack(fill="x", padx=10, pady=4)

            # 1. Powiadom gdy gotowe (wybór projektu)
            r1 = ctk.CTkFrame(add_form, fg_color="transparent"); r1.pack(fill="x", padx=10, pady=3)
            ctk.CTkCheckBox(r1, text="1. Powiadom gdy gotowe ➔ Projekt:", variable=opt_notify_var).pack(side="left")
            ctk.CTkOptionMenu(r1, variable=opt_notify_proj, values=p_vals, width=180).pack(side="right")

            # 2. Czat z AI (wybór projektu)
            r2 = ctk.CTkFrame(add_form, fg_color="transparent"); r2.pack(fill="x", padx=10, pady=3)
            ctk.CTkCheckBox(r2, text="2. Czat z AI ➔ Projekt:", variable=opt_chat_var).pack(side="left")
            ctk.CTkOptionMenu(r2, variable=opt_chat_proj, values=p_vals, width=180).pack(side="right")

            # 3. Dla każdego użytkownika osobna instancja (ON/OFF)
            r3 = ctk.CTkFrame(add_form, fg_color="transparent"); r3.pack(fill="x", padx=10, pady=3)
            ctk.CTkSwitch(r3, text="3. Dla każdego użytkownika osobna instancja (ON / OFF)", variable=opt_user_inst).pack(side="left")

            # 4. Przypisywanie guzików aplikacji pod komendy
            ctk.CTkLabel(add_form, text="4. Przypisz guziki aplikacji pod komendy (widmowe podpowiedzi jak w MC):", font=ctk.CTkFont(weight="bold")).pack(anchor="w", padx=10, pady=(6, 2))
            r4 = ctk.CTkFrame(add_form, fg_color="transparent"); r4.pack(fill="x", padx=10, pady=2)
            ctk.CTkOptionMenu(r4, variable=cmd_btn_var, values=list(self.buttons_registry.keys()), width=150).pack(side="left", padx=(0, 6))
            new_cmd_box = ctk.CTkEntry(r4, placeholder_text="Wpisz komendę aktywującą (np. /build, /gra, /audyt)...")
            new_cmd_box.pack(side="left", fill="x", expand=True, padx=4)
            def _bind_now():
                c_str = new_cmd_box.get().strip()
                if not c_str: return
                if not c_str.startswith("/"): c_str = "/" + c_str
                temp_cmd_map[c_str] = cmd_btn_var.get()
                new_cmd_box.delete(0, "end")
                cmd_list_lbl.configure(text="Przypisane komendy: " + ", ".join([f"{k} ➔ [{v}]" for k, v in temp_cmd_map.items()]))
            ctk.CTkButton(r4, text="➕ Przypisz", width=90, command=_bind_now).pack(side="right", padx=(4, 0))
            cmd_list_lbl.pack(anchor="w", padx=10, pady=4)

            ctk.CTkButton(add_form, text="💾 Zapisz konfigurację Webhooka", fg_color="#16a34a", command=save_new_wh).pack(pady=8)
            add_form.pack(after=top_wh, fill="x", padx=15, pady=6)

        ctk.CTkButton(top_wh, text="➕ Dodaj nowy", fg_color="#16a34a", command=lambda: open_wh_form(None)).pack(side="right", padx=4)

        wh_scroll = ctk.CTkScrollableFrame(t_whk)
        wh_scroll.pack(fill="both", expand=True, padx=15, pady=6)

        def render_wh_list():
            for ch in wh_scroll.winfo_children(): ch.destroy()
            cur_t = wh_type_var.get()
            lst = list(load_config().get("webhooks", []))
            filtered = [(i, x) for i, x in enumerate(lst) if x.get("type") == cur_t]
            if not filtered:
                ctk.CTkLabel(wh_scroll, text=f"Brak kanałów {cur_t}. Kliknij '➕ Dodaj nowy' powyżej.").pack(pady=20); return
            for real_idx, item in filtered:
                row = ctk.CTkFrame(wh_scroll); row.pack(fill="x", pady=4, padx=4)
                c_cnt = len(item.get("cmd_map", {}))
                inst_s = "ON" if item.get("separate_instances") else "OFF"
                summary = f"🔔 {item.get('name')} | Powiadom: {'TAK' if item.get('notify_done') else 'NIE'} | Czat AI: {'TAK' if item.get('ai_chat') else 'NIE'} | Instancje: {inst_s} | Komendy: {c_cnt}"
                ctk.CTkLabel(row, text=summary, font=ctk.CTkFont(weight="bold")).pack(side="left", padx=10, pady=8)
                ctk.CTkButton(row, text="🗑️", width=36, fg_color="#b91c1c", command=lambda idx=real_idx: (lst.pop(idx), save_config({"webhooks": lst}), render_wh_list())).pack(side="right", padx=4)
                ctk.CTkButton(row, text="✏️ Edytuj", width=75, fg_color="#0284c7", command=lambda idx=real_idx: open_wh_form(idx)).pack(side="right", padx=4)
                ctk.CTkButton(row, text="🔔 Testuj", width=70, command=lambda it=item: (notifications.send_discord_webhook(it.get("url", ""), "🔔 Test Discord z AiConnect!") if it["type"] == "Discord" else notifications.send_whatsapp_msg(it.get("phone", ""), it.get("apikey", ""), "🔔 Test WhatsApp z AiConnect!"), messagebox.showinfo("Test", "Wysłano powiadomienie!"))).pack(side="right", padx=4)

        render_wh_list()

        f = {}
        for lbl, k in [("Adres Ollamy:", "ollama_url"), ("Token GitHub:", "github_token"), ("MAC Serwera (WoL):", "server_mac"), ("Podpis:", "user_name"), ("Kontekst (num_ctx):", "num_ctx")]:
            ctk.CTkLabel(t_eng, text=lbl).pack(anchor="w", padx=15, pady=(3,0))
            e = ctk.CTkEntry(t_eng); e.insert(0, str(c.get(k, ""))); e.pack(fill="x", padx=15); f[k] = e
        ctk.CTkButton(t_eng, text="💾 Zapisz ustawienia silnika", command=lambda: (save_config({k: e.get().strip() for k, e in f.items()}), self.refresh_models(), messagebox.showinfo("OK", "Zapisano!"))).pack(pady=10)
        pe = ctk.CTkEntry(t_oll, placeholder_text="qwen3-coder:30b"); pe.pack(fill="x", padx=15, pady=10)
        ctk.CTkButton(t_oll, text="⬇ Pobierz model", command=lambda: threading.Thread(target=lambda: (engine.pull_ollama_model(pe.get()), self.after(0, self.refresh_models)), daemon=True).start()).pack(pady=6)
        ab = ctk.CTkTextbox(t_app); ab.pack(fill="both", expand=True, padx=15, pady=8); ab.insert("1.0", "\n".join(c.get("allowed_apps", [])))
        ctk.CTkButton(t_app, text="➕ Dodaj aplikację (.exe)", command=lambda: (ab.insert("end", "\n"+(filedialog.askopenfilename() or "")), save_config({"allowed_apps": [x.strip() for x in ab.get("1.0","end-1c").splitlines() if x.strip()]}))).pack(pady=6)
        title_e = ctk.CTkEntry(t_thm); title_e.insert(0, c.get("app_title", "")); title_e.pack(fill="x", padx=15, pady=8)
        ctk.CTkButton(t_thm, text="🎨 Zmień kolor tła", command=lambda: (res := colorchooser.askcolor()) and res[1] and (save_config({"c_bg": res[1]}), self.configure(fg_color=res[1]))).pack(fill="x", padx=15, pady=4)
        ctk.CTkButton(t_thm, text="🎨 Zmień kolor przycisków", command=lambda: (res := colorchooser.askcolor()) and res[1] and (save_config({"c_btn": res[1]}), self.apply_custom_theme())).pack(fill="x", padx=15, pady=4)
        ctk.CTkButton(t_thm, text="💾 Zapisz nazwę okna", command=lambda: (save_config({"app_title": title_e.get().strip()}), self.title(title_e.get().strip()))).pack(pady=8)

    def on_set_awake(self, choice):
        m_map = {"Stop": 0, "15 min": 15, "30 min": 30, "1 h": 60, "12 h": 720, "24 h": 1440}
        if choice == "Custom":
            val = ctk.CTkInputDialog(text="Podaj czas aktywności komputera w minutach:", title="Custom Czas").get_input()
            mins = int(val) if val and val.isdigit() else 0
        else:
            mins = m_map.get(choice, 0)
        power_and_hooks.set_keep_awake(mins)
        self.awake_var.set(f"⏳ {choice}" if mins > 0 else "⏳ Aktywność: Stop")

    def _get_all_webhook_commands(self) -> dict:
        cmds = {}
        for wh in load_config().get("webhooks", []):
            for cmd, btn_key in wh.get("cmd_map", {}).items():
                if cmd.strip():
                    cmds[cmd.strip()] = btn_key
        return cmds

    def _on_chat_type(self, event=None):
        txt_in = self.msg_entry.get().strip()
        if txt_in.startswith("/"):
            cmds = self._get_all_webhook_commands()
            matches = [f"👻 {c}  ➔  Uruchamia guzik: [{b}]" for c, b in cmds.items() if c.startswith(txt_in)]
            if not matches and cmds:
                matches = [f"👻 {c}  ➔  Guzik: [{b}]" for c, b in cmds.items()]
            if matches:
                self.ghost_lbl.configure(text="Podpowiedzi komend (wciśnij Enter aby aktywować):\n" + "\n".join(matches[:5]))
                self.ghost_frame.pack(before=self.msg_entry.master, fill="x", padx=8, pady=(0, 4))
                return
        self.ghost_frame.pack_forget()

    def apply_custom_theme(self):
        c = load_config(); self.title(c.get("app_title", "⚡ AI Studio"))
        if c.get("c_bg"): self.configure(fg_color=c["c_bg"])
        if c.get("c_btn"):
            for b in self.buttons_registry.values(): b.configure(fg_color=c["c_btn"])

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
        power_and_hooks.reset_idle_timer()
        msg, model = self.msg_entry.get().strip(), self.model_var.get()
        self.ghost_frame.pack_forget()
        cmds = self._get_all_webhook_commands()
        if msg in cmds:
            self.msg_entry.delete(0, "end")
            btn_key = cmds[msg]
            if btn_key in self.buttons_registry:
                self.buttons_registry[btn_key].invoke()
                messagebox.showinfo("Komenda wykonana", f"Aktywowano guzik [{btn_key}] komendą {msg}!")
            return
        if not msg or not self.current_pid: return
        if "Brak" in model or "🔴" in self.status_lbl.cget("text"):
            messagebox.showwarning("Brak połączenia z Ollamą", "Serwer Ollama jest nieaktywny (🔴 Brak Ollamy). Wybudź go lub podłącz i kliknij 🔄!")
            return
        self.msg_entry.delete(0, "end"); self.send_btn.configure(state="normal", text="⏳...")
        lmap = {"Auto":"auto","Polski":"pl","Angielski":"en","Amerykanski":"us","Niemiecki":"de","Hiszpanski":"es"}
        lang, net = lmap.get(self.lang_var.get(), "auto"), self.net_var.get()
        self.chat_box.configure(state="normal"); self.chat_box.insert("end", f"{self.cfg.get('user_name','Ty')}:\n{msg}\n⏳ AI pracuje...\n" + "-"*60 + "\n"); self.chat_box.see("end"); self.chat_box.configure(state="disabled")
        def work():
            try:
                meta = engine.send_chat_message(self.current_pid, msg, model, lang, net)
                self.after(0, lambda: (self.send_btn.configure(state="normal", text="WYŚLIJ"), self.render_chat(meta.get("history", [])), self.refresh_workspace()))
            except Exception as e:
                self.after(0, lambda: (self.send_btn.configure(state="normal", text="WYŚLIJ"), messagebox.showerror("Błąd AI", str(e))))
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
        fld = filedialog.askdirectory()
        if fld and self.current_pid: engine.import_folder_as_repo(self.current_pid, fld); self.refresh_workspace()
    def create_folder(self):
        fld = ctk.CTkInputDialog(text="Ścieżka folderu:", title="Folder").get_input()
        if fld and self.current_pid: pd = WORKSPACES_DIR / self.current_pid; t = pd / fld.strip().lstrip("/\\"); t.mkdir(parents=True, exist_ok=True); (t/".gitkeep").touch(); engine.git_commit(pd, f"Folder: {fld}"); self.refresh_workspace()
    def create_file(self):
        fn = ctk.CTkInputDialog(text="Ścieżka pliku:", title="Plik").get_input()
        if fn and self.current_pid: pd = WORKSPACES_DIR / self.current_pid; t = pd / fn.strip().lstrip("/\\"); t.parent.mkdir(parents=True, exist_ok=True); t.write_text("", encoding="utf-8"); engine.git_commit(pd, f"Plik: {fn}"); self.refresh_workspace(); self.file_var.set(fn.strip().lstrip("/\\")); self.load_editor_file(fn.strip().lstrip("/\\"))
    def upload_file(self):
        src = filedialog.askopenfilename()
        if src and self.current_pid: dest = WORKSPACES_DIR / self.current_pid / Path(src).name; shutil.copy2(src, dest); meta = engine.load_project(self.current_pid); meta["history"].append({"role":"user","content":f"📤 Wgrano: {dest.name}","files":[dest.name]}); engine.save_project(self.current_pid, meta); self.render_chat(meta["history"]); self.refresh_workspace()
    def export_single_file(self):
        rel = self.file_var.get()
        if self.current_pid and not rel.startswith("--"): src = WORKSPACES_DIR / self.current_pid / rel; dst = filedialog.asksaveasfilename(initialfile=src.name); dst and shutil.copy2(src, dst)
    def on_restore_git(self, lbl):
        for c in self.git_commits:
            if f"[{c['hash']}]" in lbl and messagebox.askyesno("Git", f"Przywrócić {c['hash']}?"): engine.restore_git_version(self.current_pid, c["hash"]); self.refresh_workspace(); self.load_editor_file(self.file_var.get()); break
    def export_zip(self):
        if self.git_commits: h = self.git_commits[0]["hash"]; dst = filedialog.asksaveasfilename(initialfile=f"projekt_{h}.zip", defaultextension=".zip"); dst and (engine.export_git_zip(self.current_pid, h, dst), messagebox.showinfo("ZIP", "Zapisano!"))
    def run_build(self):
        if self.current_pid: threading.Thread(target=lambda: self.after(0, lambda: messagebox.showinfo("Build", engine.build_project_with_autofix(self.current_pid, self.model_var.get()))), daemon=True).start()
    def wake_server_action(self):
        c = load_config(); mac = c.get("server_mac","").strip()
        if mac: deploy.wake_on_lan(mac, c.get("server_broadcast","255.255.255.255")); messagebox.showinfo("WoL", f"Wysłano sygnał wybudzenia na {mac}!")
    def voice_input_action(self):
        self.msg_entry.delete(0,"end"); self.msg_entry.insert(0,"🎤 Słucham...")
        threading.Thread(target=lambda: self.after(0, lambda: (self.msg_entry.delete(0,"end"), self.msg_entry.insert(0, voice.listen_once()))), daemon=True).start()

if __name__ == "__main__":
    AIStudioApp().mainloop()



