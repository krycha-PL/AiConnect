import speech_recognition as sr

def listen_once() -> str:
    r = sr.Recognizer()
    with sr.Microphone() as source:
        r.adjust_for_ambient_noise(source, duration=0.5)
        audio = r.listen(source, timeout=6, phrase_time_limit=15)
    return r.recognize_google(audio, language="pl-PL")
