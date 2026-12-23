"""Standalone Dot voice runtime. No legacy text bridge in this package."""
import os
from pathlib import Path
import sys

# Native, WebView2 and acoustic-model files live beside this package in
# a frozen build. Source workspaces keep them with the C# build scripts.
TOOLS=(Path(sys._MEIPASS) if hasattr(sys,"_MEIPASS") else
       Path(__file__).resolve().parents[2]/"work"/"ptt")
from OrbitDesk.localdata import local_data
HOME=(local_data() if os.name=="nt" or os.environ.get("LOCALAPPDATA")
      else Path.home()/".local"/"share")/"OrbitDesk"
STATE=HOME/"standby-state"
