from pathlib import Path
from pypdf import PdfReader
from config import WORKSPACES_DIR

def extract_knowledge_context(pid: str, query: str) -> str:
    pd = WORKSPACES_DIR / pid
    words = [w.lower() for w in query.split() if len(w) > 3]
    chunks = []
    for f in pd.rglob("*"):
        if not f.is_file() or ".git" in f.parts: continue
        text = ""
        if f.suffix.lower() == ".pdf":
            try:
                reader = PdfReader(str(f))
                text = "\n".join([page.extract_text() or "" for page in reader.pages[:15]])
            except Exception: pass
        elif f.suffix.lower() in [".md", ".txt", ".rst"] and f.name != ".project_meta.json":
            text = f.read_text(encoding="utf-8", errors="ignore")
        if text:
            score = sum(text.lower().count(w) for w in words) if words else 1
            if score > 0:
                chunks.append((score, f"\n[DOKUMENTACJA: {f.name}]\n{text[:3500]}\n"))
    chunks.sort(key=lambda x: x[0], reverse=True)
    return "".join([c[1] for c in chunks[:3]])
