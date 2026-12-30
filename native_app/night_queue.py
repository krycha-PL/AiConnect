import time, threading
import engine, deploy, notifications

queue_items = []
queue_running = False

def start_night_batch(pid: str, tasks: list[str], model_name: str, hibernate_after: bool, on_progress):
    global queue_running
    queue_running = True
    def worker():
        global queue_running
        for idx, t in enumerate(tasks, 1):
            if not queue_running: break
            on_progress(f"⏳ Zadanie {idx}/{len(tasks)}: {t[:40]}...")
            try:
                engine.send_chat_message(pid, t, model_name, "auto", False)
                notifications.notify_all(f"✅ Ukończono zadanie nocne {idx}/{len(tasks)}: {t}")
            except Exception as e:
                notifications.notify_all(f"❌ Błąd zadania {idx}: {e}")
        queue_running = False
        on_progress("🏁 Kolejka nocna zakończona!")
        if hibernate_after:
            notifications.notify_all("❄️ Wszystkie zadania nocne wykonane. Hibernuję komputer!")
            time.sleep(3)
            deploy.hibernate_local_or_remote()
    threading.Thread(target=worker, daemon=True).start()
