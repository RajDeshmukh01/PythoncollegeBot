"""
Compatibility entrypoint.
Allows running `python app.py` from backend/backend by delegating to ../app.py.
"""

from pathlib import Path
import runpy
import sys


if __name__ == "__main__":
    parent = Path(__file__).resolve().parent.parent
    sys.path.insert(0, str(parent))
    target = parent / "app.py"
    runpy.run_path(str(target), run_name="__main__")
