⚡ AiConnect (AI Studio Desktop Workstation)

AiConnect is a native Windows desktop workstation built with Python (CustomTkinter) designed to connect seamlessly to a remote Ollama server (such as a dedicated high-VRAM workstation) over a local network or encrypted mesh VPN (e.g., Tailscale).
It enables multiple users to run a lightweight, customizable local client on their own machines while offloading all heavy AI inference to a central GPU server.

✨ Key Features

• 🌐 Distributed Client-Server Architecture: Connect to any remote Ollama instance (http://<SERVER_IP>:11434). Manage models remotely (pull new models or delete unused ones directly from the UI).
• 💻 Native Desktop IDE & Live Code Editor: Split-screen workspace featuring an AI chat alongside a built-in file and folder explorer (📂+ Repo, 📁+, 📄+) with live editing.
• 📦 Multi-Format File Generation: Automatically parses and saves code files, documents, images (.png), audio (.mp3), 3D models (.stl/.obj), and archives (.zip) directly into your local project folder.
• 🕒 Built-in Git Version Control: Every AI generation, manual edit, or audit fix automatically creates a Git commit. Restore any previous version or export any snapshot as a .zip archive in one click.
• 🔍 3-Level Independent Code Audit: Opens a fresh AI session (with model switching) to inspect and fix your project across three levels:
	1. Level 1: Syntax, commands, and library imports.
	2. Level 2: Full expressions, logic blocks, and data flow.
	3. Level 3: End-to-end functionality and alignment with your original prompt.
• 🧬 Self-Editing Mode + Built-in Terminal: Inspect and modify the application's own source code (app_gui.py, engine.py, config.py) manually or with AI assistance, backed by Git version history, a live terminal, and instant app restart.
• 🖥️ Local App Sandbox for AI: Grant AI permission to launch and test specific local .exe applications (e.g., Blockbench, compilers) with live console output and automatic screenshot capture.
• 🚀 One-Click Publishing & GitHub Sync: Create new GitHub repositories, automatically push verified (✅) versions as Git tags, or deploy web projects directly to Netlify or FTP.
• ⚡ Remote Power Management (Wake-on-LAN & Hibernation): Wake the main GPU server from hibernation using a Magic Packet (⚡ Wybudź) or hibernate it remotely.
• 🎨 Full Visual & Engine Customization: Customize global or per-element colors, set a custom wallpaper, change the window icon, rename buttons, and tune temperature, num_ctx, and system prompts.

🛠️ Setup & Installation


1. On the Host GPU Server (Running Ollama)

Enable network access for Ollama and allow port 11434 through Windows Firewall:
powershell
[Environment]::SetEnvironmentVariable("OLLAMA_HOST", "0.0.0.0", "User")
New-NetFirewallRule -DisplayName "Ollama API 11434" -Direction Inbound -LocalPort 11434 -Protocol TCP -Action Allow
Używaj kodu z rozwagą.
(Restart Ollama from the system tray after running these commands).

2. On Each Client Machine

1. Install Python 3.11+ and Git for Windows.
2. Install the required Python packages:powershell
pip install customtkinter httpx duckduckgo-search pillow pyinstaller
Używaj kodu z rozwagą.
3. Launch the application:powershell
python native_app/app_gui.py
Używaj kodu z rozwagą.
(Or double-click AI_Studio_Native.bat / use the generated Desktop shortcut).
4. Open 🎨 Ustawienia (Settings), enter your Ollama server address (e.g., http://192.168.1.120:11434 or your Tailscale IP), and click Save.
