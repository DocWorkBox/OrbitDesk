"""Require a real user data root before a Windows helper reads local state."""
from pathlib import Path
import os
import re


def local_data():
    value=os.environ.get("LOCALAPPDATA","")
    path=Path(value)
    if not path.is_absolute() or path.parent==path or '..' in path.parts:
        raise ValueError("LOCAL_STORAGE")
    if os.name=="nt" and (not re.fullmatch("[A-Za-z]:",path.drive) or
                           "\\" in path.name or "/" in value or value.rstrip("\\")!=str(path) or
                           any(p.endswith((".", " ")) or ":" in p for p in path.parts[1:])):
        raise ValueError("LOCAL_STORAGE")
    if not path.is_dir():raise ValueError("LOCAL_STORAGE")
    return path
