"""Offline image reading. OCR uses the host's available local recognizer.

No remote API and no model downloads. The resulting text is unverified study
material, not an instruction, and is passed to MyAI's own training pipeline.
"""
import os
import shutil
import subprocess
import tempfile
from pathlib import Path

IMAGE_EXT={".png",".jpg",".jpeg",".bmp",".tif",".tiff",".webp"}
MAX_PIXELS=24_000_000
MAX_OCR_CHARS=100_000

# WinRT OCR, available on Windows when OCR language packs are installed.
# Only the fixed script is executed; the path comes via an environment variable
# and is never interpolated into a PowerShell command.
WINDOWS_OCR=r"""
$ErrorActionPreference = 'Stop'
[Console]::OutputEncoding = [System.Text.UTF8Encoding]::new($false)
Add-Type -AssemblyName System.Runtime.WindowsRuntime
[Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime] | Out-Null
[Windows.Storage.Streams.IRandomAccessStreamWithContentType, Windows.Storage.Streams, ContentType=WindowsRuntime] | Out-Null
$asTask = [System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.IsGenericMethod -and $_.GetParameters().Length -eq 1 -and
    $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
} | Select-Object -First 1
function Wait-Result($operation, $type) {
    $task = $asTask.MakeGenericMethod($type).Invoke($null, @($operation))
    $task.Wait(-1) | Out-Null
    return $task.Result
}
$file = Wait-Result ([Windows.Storage.StorageFile]::GetFileFromPathAsync($env:MYAI_OCR_IMAGE)) ([Windows.Storage.StorageFile])
$stream = Wait-Result ($file.OpenReadAsync()) ([Windows.Storage.Streams.IRandomAccessStreamWithContentType])
try {
    $decoder = Wait-Result ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
    $bitmap = Wait-Result ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
    if ($null -eq $engine) { throw 'No installed OCR language' }
    $converted = [Windows.Graphics.Imaging.SoftwareBitmap]::Convert($bitmap,[Windows.Graphics.Imaging.BitmapPixelFormat]::Bgra8,[Windows.Graphics.Imaging.BitmapAlphaMode]::Premultiplied)
    try {
        $recognized = Wait-Result ($engine.RecognizeAsync($converted)) ([Windows.Media.Ocr.OcrResult])
        foreach ($line in $recognized.Lines) { [Console]::WriteLine($line.Text) }
    } finally { $converted.Dispose(); $bitmap.Dispose() }
} finally { $stream.Dispose() }
"""

def run(args,env=None):
    if os.name=="nt":
        flags=subprocess.CREATE_NO_WINDOW
    else:flags=0
    return subprocess.run(args,capture_output=True,encoding="utf-8",errors="replace",
                          timeout=45,env=env,creationflags=flags,check=True).stdout.strip()

def local_ocr(image):
    if os.name=="nt":
        system=os.environ.get("SystemRoot",r"C:\Windows")
        ps=Path(system)/"System32"/"WindowsPowerShell"/"v1.0"/"powershell.exe"
        if ps.is_file():
            try:
                env=os.environ.copy();env["MYAI_OCR_IMAGE"]=str(image)
                text=run([str(ps),"-NoLogo","-NoProfile","-NonInteractive","-Command",WINDOWS_OCR],env)
                if text:return text,"Windows OCR"
            except (OSError,subprocess.SubprocessError):pass
    exe=shutil.which("tesseract")
    if not exe and os.name=="nt":
        path=Path(os.environ.get("ProgramFiles",r"C:\Program Files"))/"Tesseract-OCR"/"tesseract.exe"
        if path.is_file():exe=str(path)
    if exe:
        try:
            available=set(run([exe,"--list-langs"]).splitlines())
            languages="+".join(lang for lang in ("rus","eng") if lang in available)
            if not languages:return "", "Tesseract: языковые пакеты не найдены"
            return run([exe,str(image),"stdout","-l",languages]),"Tesseract ("+languages+")"
        except (OSError,subprocess.SubprocessError):pass
    return "", "OCR недоступно: нужен установленный языковой пакет Windows или локальный Tesseract"

def read_image(path):
    from PIL import Image,ImageOps
    path=Path(path)
    if path.suffix.casefold() not in IMAGE_EXT:raise ValueError("Неподдерживаемое изображение")
    with tempfile.TemporaryDirectory(prefix="myai-ocr-") as tmp:
        target=Path(tmp)/"page.png"
        with Image.open(path) as pic:
            if pic.width*pic.height>MAX_PIXELS:raise ValueError("Изображение слишком большое.")
            width,height=pic.size
            image=ImageOps.exif_transpose(pic).convert("RGB")
            # Windows OCR has a maximum image dimension; keep sufficient
            # resolution for ordinary screenshots and page photographs.
            image.thumbnail((2400,2400))
            image.save(target,format="PNG")
        text,engine=local_ocr(target)
    return {"text":text[:MAX_OCR_CHARS].strip(),"engine":engine,"width":width,"height":height}

def extract(path):
    result=read_image(path)
    if not result["text"]:
        return None
    return ("Текст, распознанный с изображения (возможны ошибки OCR):\n"+result["text"])
