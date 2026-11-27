import os
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import test_reckn as tr


def test_partition_splits_mixed_app_putting_transactional_last(tmp_path):
    app = tmp_path / "apps" / "orders"
    app.mkdir(parents=True)
    (app / "test_normal.py").write_text("from django.test import TestCase\n", encoding="utf-8")
    (app / "test_race.py").write_text("from django.test import TransactionTestCase\n", encoding="utf-8")

    normal, tx = tr.partition_test_labels(tmp_path, ["apps.orders"])
    assert normal == ["apps.orders.test_normal"]
    assert tx == ["apps.orders.test_race"]


def test_partition_keeps_pure_normal_directory_unexpanded(tmp_path):
    app = tmp_path / "apps" / "marketplace"
    app.mkdir(parents=True)
    (app / "test_tiles.py").write_text("from django.test import TestCase\n", encoding="utf-8")

    normal, tx = tr.partition_test_labels(tmp_path, ["apps.marketplace"])
    assert normal == ["apps.marketplace"]
    assert tx == []


def test_db_lock_blocks_live_pid_and_clears_stale_pid(tmp_path):
    lock_file = tmp_path / "reckn-test-testdb.lock"
    # Live current PID blocks acquisition.
    lock_file.write_text(str(os.getpid()), encoding="utf-8")
    with pytest.raises(RuntimeError, match="holds the lock"):
        with tr.test_db_lock("testdb", lock_dir=tmp_path):
            pass

    # Stale PID is cleared and lock succeeds.
    lock_file.write_text("99999999", encoding="utf-8")
    with tr.test_db_lock("testdb", lock_dir=tmp_path) as lf:
        assert lf.exists()
    assert not lock_file.exists()
