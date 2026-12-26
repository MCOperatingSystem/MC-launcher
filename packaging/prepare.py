"""Puts the release's version (and the CurseForge key, if there is one) in the code, for the Windows and
Mac versions. stage.sh does it for the Linux packages.  python packaging/prepare.py VERSION"""

import os
import re
import sys

root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
file = os.path.join(root, "src", "mcos_launcher", "__init__.py")
with open(file, encoding="utf-8") as f:
    text = f.read()
with open(file, "w", encoding="utf-8") as f:
    f.write(re.sub(r"(?m)^__version__ = .*", f'__version__ = "{sys.argv[1]}"', text))
if os.environ.get("CURSEFORGE_API_KEY"):
    with open(os.path.join(root, "data", "curseforge-api-key"), "w", encoding="utf-8") as f:
        f.write(os.environ["CURSEFORGE_API_KEY"])
