import ctypes, time, threading

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002

configured_minutes = 15
keep_awake_until = time.time() + (15 * 60)
timer_running = False

def set_keep_awake(minutes: int):
    global configured_minutes, keep_awake_until, timer_running
    configured_minutes = minutes
    if minutes <= 0:
        keep_awake_until = 0.0
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
        return
    keep_awake_until = time.time() + (minutes * 60)
    if not timer_running:
        timer_running = True
        threading.Thread(target=_awake_loop, daemon=True).start()

def reset_idle_timer():
    global keep_awake_until
    if configured_minutes > 0:
        keep_awake_until = time.time() + (configured_minutes * 60)

def _awake_loop():
    global timer_running
    while time.time() < keep_awake_until:
        ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
        time.sleep(20)
    ctypes.windll.kernel32.SetThreadExecutionState(ES_CONTINUOUS)
    timer_running = False
