import base64
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import fetch_attachments as fa


class FakeOdoo:
    def __init__(self, meta, blobs):
        self.meta = meta
        self.blobs = blobs
        self.read_calls = []

    def call(self, model, method, args, kwargs):
        assert model == "ir.attachment"
        if method == "search_read":
            return self.meta
        if method == "read":
            att_id = args[0][0]
            self.read_calls.append(att_id)
            return [{"datas": self.blobs.get(att_id, "")}]
        raise AssertionError(method)


def test_sanitize_filename_strips_traversal_and_illegal_chars():
    assert fa.sanitize_filename("../../evil:name?.png", 7) == "evil_name_.png"
    assert fa.sanitize_filename("...", 42) == "attachment-42"


def test_fetch_downloads_caches_and_respects_size_limit(tmp_path):
    payload = b"hello-image-bytes"
    fake = FakeOdoo(
        meta=[
            {"id": 10, "res_id": 3741, "name": "preview.png", "mimetype": "image/png", "file_size": len(payload)},
            {"id": 11, "res_id": 3741, "name": "huge.mp4", "mimetype": "video/mp4", "file_size": 100 * 1024 * 1024},
        ],
        blobs={10: base64.b64encode(payload).decode("ascii")},
    )

    out = tmp_path / "assets"
    res1 = fa.fetch_task_attachments(fake, [3741], out, max_mb=10.0)
    assert [r["status"] for r in res1] == ["downloaded", "skipped (> 10.0MB)"]
    assert (out / "3741" / "preview.png").read_bytes() == payload
    assert fake.read_calls == [10]

    # Second run skips already-cached file without re-reading datas from Odoo.
    res2 = fa.fetch_task_attachments(fake, [3741], out, max_mb=10.0)
    assert res2[0]["status"] == "cached"
    assert fake.read_calls == [10]
