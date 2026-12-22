import sys
from pathlib import Path

# Ensure the ARCOVA project root is importable so `ai_pipeline.*` works from backend/
_project_root = Path(__file__).resolve().parents[2]
if str(_project_root) not in sys.path:
    sys.path.insert(0, str(_project_root))

# ARCOVA backend application package