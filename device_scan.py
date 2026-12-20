"""Read-only local document discovery, excluding sensitive and system paths."""
import os
import ctypes
from pathlib import Path
EXT = {'.pdf','.docx','.xlsx','.txt','.md','.csv'}
SKIP = {'windows','program files','program files (x86)','programdata','appdata','system volume information','$recycle.bin','recovery','local_data','.git','.venv','node_modules','credentials','secrets','passwords','browser','browsers','chrome','firefox','edge','mozilla','ssh','gnupg','onedrive','dropbox','google drive'}
def scan_files(education, project, cancelled):
    roots = [education]
    if os.name == 'nt':
        for letter in 'ABCDEFGHIJKLMNOPQRSTUVWXYZ':
            drive = letter + ':\\'
            if ctypes.windll.kernel32.GetDriveTypeW(drive) == 3:
                roots.append(Path(drive))
    seen = set()
    for base in roots:
        for folder, dirs, files in os.walk(base, followlinks=False):
            if cancelled():
                return
            dirs[:] = [d for d in dirs if d.lower() not in SKIP and not d.startswith('.') and not (Path(folder)/d).is_symlink() and not (Path(folder)/d).is_junction()] if hasattr(Path, 'is_junction') else [d for d in dirs if d.lower() not in SKIP and not d.startswith('.') and not (Path(folder)/d).is_symlink() and not (getattr(os.lstat(Path(folder)/d), 'st_file_attributes', 0) & 1024)]
            for name in files:
                if cancelled():
                    return
                p = Path(folder)/name
                if p.suffix.lower() not in EXT or any(x in name.lower() for x in ('password','secret','credential','парол','ключ','token')):
                    continue
                try:
                    if p.is_symlink() or getattr(p.stat(), 'st_file_attributes', 0) & 1024:
                        continue
                    key = str(p.resolve()).casefold()
                    if key not in seen:
                        seen.add(key)
                        yield p
                except OSError:
                    continue
