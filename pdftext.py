"""Reads PDF pages in a few helper processes, so several long reports opened at once do not slow each other down."""
import io
import os
import tempfile
import threading
import time
from concurrent.futures import FIRST_COMPLETED, ProcessPoolExecutor, wait
from functools import lru_cache

CHUNK = 6  # pages per piece of work
AT_ONCE = 4  # pieces of one PDF in the queue at a time, so PDFs opened together take turns
WORKERS = max(1, min(8, (os.cpu_count() or 2) // 2))
_POOL = None
_LOCK = threading.Lock()


@lru_cache(maxsize=4)
def _reader(path):
    from pypdf import PdfReader
    with open(path, "rb") as f:
        return PdfReader(io.BytesIO(f.read()))


def _texts(path, first, last):
    """[(page number, text)] for some pages; runs in a helper process."""
    out = []
    for n in range(first, last):
        try:
            out.append((n + 1, _reader(path).pages[n].extract_text() or ""))
        except Exception:
            continue  # one damaged page must not lose the others
    return out


def _pool():
    global _POOL
    with _LOCK:
        if _POOL is None:
            _POOL = ProcessPoolExecutor(WORKERS)
        return _POOL


def _drop_pool():
    global _POOL
    with _LOCK:
        pool, _POOL = _POOL, None
    if pool:
        pool.shutdown(wait=False, cancel_futures=True)


def warm():
    """Starts the helpers early, so the first PDF does not wait for them."""
    try:
        for _ in range(WORKERS):
            _pool().submit(_texts, "", 0, 0)
    except Exception:
        _drop_pool()


def _here(data, count, seconds):
    from pypdf import PdfReader
    pages, end, out = PdfReader(io.BytesIO(data)).pages, time.time() + seconds, []
    for n in range(count):
        if time.time() > end:
            break
        out.append((n + 1, pages[n].extract_text() or ""))
    return out


def page_texts(data, limit, seconds=8):
    """[(page number, text)] in page order: every page that could be read in time."""
    from pypdf import PdfReader
    count = min(limit, len(PdfReader(io.BytesIO(data)).pages))
    if count <= 4:
        return _here(data, count, seconds)
    handle, path = tempfile.mkstemp(suffix=".pdf")
    jobs = []
    try:
        with os.fdopen(handle, "wb") as f:
            f.write(data)
        end, todo, out = time.time() + seconds, list(range(0, count, CHUNK)), []
        while todo or jobs:
            while todo and len(jobs) < AT_ONCE:
                first = todo.pop(0)
                jobs.append(_pool().submit(_texts, path, first, min(first + CHUNK, count)))
            done, waiting = wait(jobs, timeout=max(0, end - time.time()), return_when=FIRST_COMPLETED)
            jobs = list(waiting)
            for j in done:
                out += j.result()
            if time.time() >= end:
                break
        return sorted(out)
    except Exception as e:
        print("pdf helpers failed, reading here:", e)
        _drop_pool()
        return _here(data, count, 5)
    finally:
        for j in jobs:
            j.cancel()
        try:
            os.remove(path)
        except OSError:
            pass
