import speech_recognition as sr
import subprocess
import pyttsx3

class Speech:
    def __init__(self, voice_name="Samantha", rate=180):
        self.r = sr.Recognizer()
        self.voice_name = voice_name
        self.rate = rate

    def _new_engine(self):
        engine = pyttsx3.init()
        engine.setProperty('rate', self.rate)
        for v in engine.getProperty("voices"):
            if self.voice_name.lower() in getattr(v, "name", ""):
                engine.setProperty('voice', v.id)
                break
        return engine

    def capture(self):
        with sr.Microphone() as source:
            self.r.adjust_for_ambient_noise(source, duration=0.4)
            audio = self.r.listen(source)
        try:
            return self.r.recognize_google(audio)
        except:
            return ""

    import subprocess

    def speak(self, response):
        try:
            subprocess.run(["say", "-v", self.voice_name, "-r", str(self.rate), response])
        except Exception as e:
            print(f"Error: {e}")
