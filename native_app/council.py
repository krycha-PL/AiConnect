import httpx
from config import load_config
import engine

def run_council_pipeline(pid: str, task: str, model_arch: str, model_crit: str, model_opt: str) -> str:
    url = engine.get_ollama_base()
    ctx = int(load_config().get("num_ctx", 16384))
    def ask(m, sys_p, usr_p):
        r = httpx.Client(trust_env=False).post(url + "/api/chat", json={"model": m, "messages": [{"role": "system", "content": sys_p}, {"role": "user", "content": usr_p}], "stream": False, "options": {"temperature": 0.3, "num_ctx": ctx}}, timeout=None)
        return r.json().get("message", {}).get("content", "")

    plan = ask(model_arch, "Jesteś Głównym Architektem. Zaprojektuj rozwiązanie i napisz pełny kod.", task)
    critique = ask(model_crit, "Jesteś Krytykiem i Testerem. Wskaż błędy, luki bezpieczeństwa i braki w tym kodzie.", f"Zadanie: {task}\n\nKod Architekta:\n{plan}")
    final_res = ask(model_opt, "Jesteś Optymalizatorem. Popraw kod na podstawie uwag Krytyka i zwróć pliki w formacie <<<FILE:nazwa.ext>>>\nkod\n<<<END_FILE>>>", f"Zadanie: {task}\n\nKod:\n{plan}\n\nUwagi Krytyka:\n{critique}")
    cr, gf = engine.parse_and_save_files(engine.WORKSPACES_DIR / pid, final_res)
    if gf: engine.git_commit(engine.WORKSPACES_DIR / pid, f"🏛️ Rada Ekspertów: {', '.join(gf)}")
    return f"=== 1. ARCHITEKT ===\n{plan[:600]}...\n\n=== 2. KRYTYK ===\n{critique[:600]}...\n\n=== 3. WYNIK KOŃCOWY ===\n{cr}"
