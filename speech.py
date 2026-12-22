"""Opt-in local speech output, independent of internet and MyAI's model."""
import os
import shutil
import subprocess
import sys
import threading
from pathlib import Path

SCRIPT=r"""
$ErrorActionPreference='Stop'
[Console]::InputEncoding=[System.Text.UTF8Encoding]::new($false)
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$voice = New-Object System.Speech.Synthesis.SpeechSynthesizer
try {
    $text=[Console]::In.ReadToEnd()
    if ($text -match '[А-Яа-яЁё]') {
        $rus=$voice.GetInstalledVoices() | Where-Object { $_.Enabled -and $_.VoiceInfo.Culture.Name -like 'ru-*' } | Select-Object -First 1
        if ($null -eq $rus) { throw 'Russian local text-to-speech voice is not installed' }
        $voice.SelectVoice($rus.VoiceInfo.Name)
    }
    $voice.Speak($text)
} finally { $voice.Dispose() }
"""

def command():
    if os.name=="nt":
        ps=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
        if ps.is_file():return [str(ps),"-NoLogo","-NoProfile","-NonInteractive","-Command",SCRIPT]
    else:
        exe=shutil.which("espeak-ng") or shutil.which("espeak")
        if exe:return [exe,"--stdin","-v","ru"]
    return None

class Speech:
    def __init__(self,on_error=lambda message:None):
        self.on_error=on_error
        self.process=None
    def available(self):
        return command() is not None
    def stop(self):
        p=self.process
        self.process=None
        if p and p.poll() is None:
            try:p.terminate()
            except OSError:pass
    def say(self,text):
        if not text.strip():return
        args=command()
        if not args:
            self.on_error("На устройстве нет доступного локального синтезатора речи.")
            return
        self.stop()
        try:
            # Text travels over stdin, never as code, markup or shell arguments.
            if os.name=="nt" and getattr(sys,"frozen",False):
                import ctypes
                ctypes.windll.kernel32.SetDllDirectoryW(None)
            try:
                p=subprocess.Popen(args,stdin=subprocess.PIPE,stdout=subprocess.DEVNULL,
                  stderr=subprocess.PIPE,encoding="utf-8",errors="replace",
                  creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
            finally:
                if os.name=="nt" and getattr(sys,"frozen",False):
                    ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
            self.process=p
        except OSError:
            self.on_error("Не удалось запустить локальный голос.")
            return
        def wait():
            try:
                _,err=p.communicate(text[:12000],timeout=600)
                if self.process is p and p.returncode:
                    self.on_error("Не удалось озвучить ответ. Проверь установленный русский голос Windows.")
            except (OSError,subprocess.SubprocessError):
                if self.process is p:
                    self.stop()
                    self.on_error("Озвучивание остановлено.")
        threading.Thread(target=wait,daemon=True).start()

# DictationGrammar in System.Speech uses a locally installed SAPI recognizer.
# Do not use Windows cloud dictation, microphones in the background, or a
# downloaded speech model. Recognize a single finite utterance upon a click.
LISTEN_SCRIPT=r"""
$ErrorActionPreference='Stop'
[Console]::OutputEncoding=[System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Speech
$ri=[System.Speech.Recognition.SpeechRecognitionEngine]::InstalledRecognizers() |
    Where-Object { $_.Culture.Name -like 'ru-*' } | Select-Object -First 1
if ($null -eq $ri) { '{"error":"no_russian_recognizer"}'; exit }
$rec=[System.Speech.Recognition.SpeechRecognitionEngine]::new($ri)
try {
    $rec.LoadGrammar([System.Speech.Recognition.DictationGrammar]::new())
    $rec.SetInputToDefaultAudioDevice()
    $rec.InitialSilenceTimeout=[TimeSpan]::FromSeconds(8)
    $rec.EndSilenceTimeout=[TimeSpan]::FromSeconds(1)
    $rec.EndSilenceTimeoutAmbiguous=[TimeSpan]::FromSeconds(1.5)
    $result=$rec.Recognize([TimeSpan]::FromSeconds(15))
    if ($null -eq $result) { '{"text":"","confidence":0}' }
    else { @{text=$result.Text; confidence=$result.Confidence} | ConvertTo-Json -Compress }
} finally { $rec.Dispose() }
"""

def recognizer_command():
    if os.name!="nt":return None
    ps=Path(os.environ.get("SystemRoot",r"C:\Windows"))/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
    return [str(ps),"-NoLogo","-NoProfile","-NonInteractive","-Command",LISTEN_SCRIPT] if ps.is_file() else None

def parse_recognition(output):
    import json
    try:
        row=json.loads(output.strip())
        if row.get("error")=="no_russian_recognizer":
            return "", "Нет установленного локального русского распознавателя речи Windows."
        text=str(row.get("text","")).strip()
        confidence=float(row.get("confidence",0))
        if not text or confidence<.45:
            return "", "Не расслышал. Попробуй сказать ещё раз."
        return text[:2000],""
    except (ValueError,TypeError,AttributeError):
        return "", "Не удалось получить распознанную речь."

def spoken_command(text):
    """Recognize common explicit teacher prefixes as chat commands."""
    import re
    return re.sub(r"^\s*(ответ|описание фото|место|предмет|человек)\s+(?=[^:])",r"\1: ",text,flags=re.I)

def listen(cancel=lambda:False):
    import time
    args=recognizer_command()
    if not args:return "", "Локальный микрофонный режим пока доступен только на Windows."
    if cancel():return "", "Запись остановлена."
    try:
        if os.name=="nt" and getattr(sys,"frozen",False):
            import ctypes
            ctypes.windll.kernel32.SetDllDirectoryW(None)
        try:
            p=subprocess.Popen(args,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.PIPE,
                encoding="utf-8",errors="replace",creationflags=subprocess.CREATE_NO_WINDOW if os.name=="nt" else 0)
        finally:
            if os.name=="nt" and getattr(sys,"frozen",False):
                ctypes.windll.kernel32.SetDllDirectoryW(sys._MEIPASS)
        deadline=time.monotonic()+35
        while p.poll() is None:
            if cancel() or time.monotonic()>deadline:
                p.terminate()
                try:p.communicate(timeout=3)
                except subprocess.TimeoutExpired:p.kill();p.communicate()
                return "", "Запись остановлена." if cancel() else "Не удалось расслышать речь за отведённое время."
            time.sleep(.1)
        out,_=p.communicate()
        if p.returncode:return "", "Не удалось использовать локальный микрофон или русский распознаватель Windows."
        return parse_recognition(out)
    except OSError:
        return "", "Не удалось открыть локальный микрофон."
