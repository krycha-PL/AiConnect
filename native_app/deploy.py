import socket, zipfile, ftplib, subprocess
from pathlib import Path
import httpx
from config import WORKSPACES_DIR, load_config

def wake_on_lan(mac_address: str, broadcast_ip: str = "255.255.255.255", port: int = 9):
    mac_clean = mac_address.replace(":", "").replace("-", "").replace(".", "").strip()
    if len(mac_clean) != 12:
        raise ValueError("Nieprawidłowy adres MAC (np. AA:BB:CC:DD:EE:FF)")
    data = bytes.fromhex("FF" * 6 + mac_clean * 16)
    with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
        sock.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
        sock.sendto(data, (broadcast_ip.strip() or "255.255.255.255", port))

def hibernate_local_or_remote(remote_ip: str = "", user: str = "", password: str = ""):
    if not remote_ip.strip() or remote_ip.strip() in ["127.0.0.1", "localhost"]:
        subprocess.run(["shutdown", "/h"], shell=True)
    else:
        subprocess.run(["ssh", f"{user}@{remote_ip}", "shutdown /h"], shell=True)

def github_create_repo(repo_name: str, private: bool = True) -> str:
    token = load_config().get("github_token", "").strip()
    if not token:
        raise RuntimeError("Najpierw wpisz swój Token GitHub w Ustawieniach!")
    r = httpx.Client(trust_env=False).post(
        "https://github.com",
        headers={"Authorization": f"Bearer {token}", "Accept": "application/vnd.github+json"},
        json={"name": repo_name.strip(), "private": private, "auto_init": False},
        timeout=15.0
    )
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Błąd GitHub API ({r.status_code}): {r.json().get('message', r.text[:200])}")
    return r.json()["clone_url"]

def github_push_verified_version(pid: str, repo_url: str, version_tag: str = ""):
    token = load_config().get("github_token", "").strip()
    if not token:
        raise RuntimeError("Brak zapisanego Tokena GitHub w Ustawieniach!")
    pd = WORKSPACES_DIR / pid
    clean_url = repo_url.strip().replace("https://", "")
    auth_url = f"https://{token}@{clean_url}"
    subprocess.run(["git", "init"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "remote", "remove", "origin"], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "remote", "add", "origin", auth_url], cwd=str(pd), capture_output=True)
    subprocess.run(["git", "branch", "-M", "main"], cwd=str(pd), capture_output=True)
    if version_tag:
        subprocess.run(["git", "tag", "-f", version_tag], cwd=str(pd), capture_output=True)
    res = subprocess.run(["git", "push", "-u", "origin", "main", "--tags", "--force"], cwd=str(pd), capture_output=True, text=True)
    if res.returncode != 0:
        raise RuntimeError(f"Błąd wysyłania na GitHub: {res.stderr[:250]}")

def deploy_to_netlify(pid: str, netlify_token: str, site_id: str = "") -> str:
    pd = WORKSPACES_DIR / pid
    zip_path = WORKSPACES_DIR / f"deploy_{pid}.zip"
    with zipfile.ZipFile(zip_path, "w") as zf:
        for item in pd.rglob("*"):
            if item.is_file() and ".git" not in item.parts and item.name != ".project_meta.json" and not item.name.endswith(".zip"):
                zf.write(item, arcname=item.relative_to(pd))
    headers = {"Authorization": f"Bearer {netlify_token.strip()}", "Content-Type": "application/zip"}
    url = f"https://netlify.com{site_id.strip()}/deploys" if site_id.strip() else "https://netlify.com"
    r = httpx.Client(trust_env=False).post(url, headers=headers, content=zip_path.read_bytes(), timeout=60.0)
    if r.status_code not in (200, 201):
        raise RuntimeError(f"Błąd Netlify ({r.status_code}): {r.text[:250]}")
    data = r.json()
    return data.get("ssl_url") or data.get("url") or "Opublikowano na Netlify!"

def deploy_to_ftp(pid: str, host: str, user: str, passwd: str, remote_dir: str = "/"):
    pd = WORKSPACES_DIR / pid
    with ftplib.FTP(host.strip(), timeout=20) as ftp:
        ftp.login(user.strip(), passwd.strip())
        if remote_dir and remote_dir != "/":
            ftp.cwd(remote_dir)
        for item in pd.rglob("*"):
            if item.is_file() and ".git" not in item.parts and item.name != ".project_meta.json" and not item.name.endswith(".zip"):
                rel = item.relative_to(pd)
                parts = rel.parts[:-1]
                for p in parts:
                    try: ftp.mkd(p)
                    except Exception: pass
                    ftp.cwd(p)
                with open(item, "rb") as f:
                    ftp.storbinary(f"STOR {item.name}", f)
                for _ in parts:
                    ftp.cwd("..")
