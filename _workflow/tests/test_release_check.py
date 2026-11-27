import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import release_check as rc


def test_extract_cards_and_migrations():
    subjects = [
        "feat(marketplace): tiles (RECKN-3742)",
        "fix(chat): guard (reckn-3745)",
        "chore: bump deps",
        "test: pin RECKN-3742",
    ]
    assert rc.extract_cards(subjects) == ["RECKN-3742", "RECKN-3745"]

    added = [
        "apps/marketplace/migrations/0042_category_tiles.py",
        "apps/marketplace/migrations/__init__.py",
        "apps/marketplace/models.py",
    ]
    assert rc.extract_migrations(added) == ["apps/marketplace/migrations/0042_category_tiles.py"]


def test_extract_added_env_vars_ignores_removed_lines_and_values():
    diff = """+++ b/apps/marketplace/views.py
-old = os.getenv('OLD_VAR')
+a = os.environ['NEW_API_KEY']
+b = os.getenv("FEATURE_FLAG_X", "secret-val")
+c = process.env.EXPO_PUBLIC_NEW_MODE
"""
    assert rc.extract_added_env_vars(diff) == ["EXPO_PUBLIC_NEW_MODE", "FEATURE_FLAG_X", "NEW_API_KEY"]


def test_classify_mobile_impact():
    assert rc.classify_mobile_impact([]) == ("NONE", [])
    assert rc.classify_mobile_impact(["src/screens/Home.tsx"]) == ("JS_ONLY", [])
    impact, triggers = rc.classify_mobile_impact(["src/screens/Home.tsx", "app.config.ts", "pnpm-lock.yaml"])
    assert impact == "NATIVE_OR_DEPS"
    assert triggers == ["app.config.ts", "pnpm-lock.yaml"]
