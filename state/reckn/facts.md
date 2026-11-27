---
project: reckn
kind: facts
updated_at: 2026-11-26T19:00:00-05:00
engram_sync: done
engram_topic: reckn/facts
---

# Facts — reckn

Dated, confirmed personal facts (see _workflow/knowledge-routing.md). Newest first.

- **2026-11-26: RECKN-3742 (entertainer category tiles) merged to `dev`.** reckn-backend #703 (`a6e8b786`), customer-expo #301 (`8bafa231`).
  - **Next staging/prod promotion:** apply `marketplace/0013_category_tiles` and `marketplace/0014_seed_entertainer_tiles`. Both are reversible; 0014 changes entertainer categories only.
  - **After the deploy, on each environment:** run `python manage.py load_category_tiles`. It uploads 10 tile photos to S3 and is idempotent. Without it the app shows gradient tiles.
  - **Before prod:** a read-only count of entertainer profiles (FR7). There were 0 on 2026-11-23.
  - ESP is unaffected.
  - The decision record is `opencode-prompts/reckn-2026-11-25-entertainer/decisions/3742.md`.
