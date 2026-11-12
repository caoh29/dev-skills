import sys
from pathlib import Path

# collect_brief.py lives one level up; import it as a plain module.
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
