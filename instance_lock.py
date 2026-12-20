"""OS-backed lock per installation, automatically released after exit/crash."""
import os
from pathlib import Path

class InstanceLock:
    def __init__(self,path):
        self.path=Path(path);self.file=None
    def acquire(self):
        self.path.parent.mkdir(parents=True,exist_ok=True)
        f=self.path.open("a+b")
        try:
            if os.name=="nt":
                import msvcrt
                if f.seek(0,2)==0:f.write(b"0");f.flush()
                f.seek(0);msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
            else:
                import fcntl
                fcntl.flock(f.fileno(),fcntl.LOCK_EX|fcntl.LOCK_NB)
        except OSError:
            f.close();return False
        self.file=f;return True
    def release(self):
        if self.file:
            self.file.close();self.file=None
