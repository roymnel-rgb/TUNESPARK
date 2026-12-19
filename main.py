"""Android entry point.

pyside6-android-deploy requires the app's main file to be named exactly
`main.py` and to live at the project root (see docs/ANDROID.md). The desktop
app is unaffected: it's still launched with `python -m tunespark` /
`tunespark/__main__.py`, which this just calls into.
"""
import sys

from tunespark.__main__ import main

if __name__ == "__main__":
    sys.exit(main())
