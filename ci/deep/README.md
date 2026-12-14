# Repository and integration checks

The existing Python tests job checks the Pipenv lock and export, verifies installed dependencies and Celery in the Toolforge image, and runs the following offline tests on pull requests to master and pushes to master.

- Process 300 generated articles twice with fixed metadata and compare the entire resulting wikitext.
- Use a threaded Celery worker with disposable Redis 6.0.16 to check overlapping requests, result isolation, status streams, stalled retrieval, recovery after a failed job and workload boundaries. Process the maximum supported reference count once and reject requests above the count and byte limits.

## Repository checks

From the repository root, run the checker tests and inspect the staged Git snapshot with

```bash
python3 -B -m unittest discover -s .github/scripts -p test_check_repository.py
python3 .github/scripts/check_repository.py
```

File and directory names must use printable ASCII without whitespace and be unique on case-insensitive filesystems. Text must be UTF-8 in NFC form without a leading BOM or NUL bytes. Workflow YAML also excludes Unicode format characters (Cf). The checker skips content validation for the screenshot and four Material Icons font files listed in `BINARY_PATHS`. Add new binary assets there by exact path.

## Reproducing an integration failure

Run from the repository root in a disposable Python 3.13 environment. Use the same dependency versions as the workflow. Hypothesis prints a minimized example and reproduction data on failure.

```bash
export PYTHONPATH="$PWD/refill-api.toolforge.org/www/python/src"
export PYWIKIBOT_NO_USER_CONFIG=2
python -m pip install -r "$PYTHONPATH/requirements.txt" hypothesis==6.173.2
python ci/deep/test_articles.py
```

For worker tests, start a fresh disposable Redis instance in a second terminal with `docker run --rm -p 127.0.0.1:16380:6379 redis:6.0.16`. Run `python ci/deep/test_worker.py` in the first terminal. The worker logs one deliberate task failure during the recovery test. Stop the disposable container when finished.
