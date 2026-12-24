"""Asks Hugging Face for the license, current version and base model of `hf-style` names.

Only the model name is sent, to huggingface.co, without any token. No weights are downloaded. Answers are
cached so that repeat scans are faster. Everything returned is treated as untrusted text.
"""
import http.client
import json
import os
import re
import tempfile
import threading
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from urllib.parse import quote, urlsplit

from .. import __version__
from ..checks import licenses
from ..checks.rules import order
from ..core.model import ScanResult

API = "https://huggingface.co/api/models/"
MODEL_ID = re.compile(r"[A-Za-z0-9][\w.-]{0,95}(?:/[A-Za-z0-9][\w.-]{0,95})?", re.ASCII)
STANDARD = {"mit", "apache-2.0", "bsd-2-clause", "bsd-3-clause", "cc-by-4.0", "cc0-1.0"}
SHA = re.compile(r"[0-9a-f]{40}")
LINK = re.compile(r"https://(?:[A-Za-z0-9._~/?=&:+-]|%[0-9A-Fa-f]{2}){1,190}")
TIMEOUT = 10
MAX_BYTES = 5 * 1024 * 1024
MAX_REQUESTS = 400         # Hugging Face allows 500 anonymous requests in five minutes
GIVE_UP_AFTER = 5          # network failures in a row
WORKERS = 6
KEEP = {"found": 7 * 86400, "not-found": 86400}  # seconds an answer stays in the cache


class Unavailable(Exception):
    """The question could not be answered; try again another time."""


class RateLimited(Unavailable):
    pass


class _StayOnHost(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, request, fp, code, message, headers, new_url):
        target = urlsplit(new_url)
        if target.scheme != "https" or target.netloc != "huggingface.co":
            return None
        return super().redirect_request(request, fp, code, message, headers, new_url)


def _text(value) -> str | None:
    return value[:200] if isinstance(value, str) and value else None


def _texts(value) -> list[str]:
    values = value if isinstance(value, list) else [value]
    return [t for t in map(_text, values) if t][:10]


def parse(data: dict) -> dict:
    """Pick the fields we use out of Hugging Face's answer."""
    card = data.get("cardData") if isinstance(data.get("cardData"), dict) else {}
    tags = [t for t in data.get("tags", []) if isinstance(t, str)] if isinstance(data.get("tags"), list) else []
    licenses = _texts(card.get("license")) or _texts([t[8:] for t in tags if t.startswith("license:")])
    custom = licenses == ["other"] or (not licenses and bool(_text(card.get("license_name"))))
    if licenses in ([], ["other"]):  # some authors give only the name
        licenses = _texts(card.get("license_name")) or licenses
    if len(licenses) == 1 and licenses[0].lower() in STANDARD:
        custom = False  # filed as "other", but the name given is a well known license
    sha = _text(data.get("sha"))
    link = _text(card.get("license_link"))
    return {"status": "found", "id": _text(data.get("id")),
            "license": " / ".join(licenses) or None,
            "custom": custom,  # the author's own terms, not a standard license
            "licenseLink": link if custom and link and LINK.fullmatch(link) else None,
            "sha": sha if sha and SHA.fullmatch(sha) else None,
            "gated": data.get("gated") not in (False, None),
            "baseModels": _texts(card.get("base_model"))}


def fetch(model_id: str) -> dict:
    request = urllib.request.Request(API + quote(model_id), headers={"User-Agent": f"aimanifest/{__version__}"})
    try:
        with urllib.request.build_opener(_StayOnHost).open(request, timeout=TIMEOUT) as response:
            body = response.read(MAX_BYTES + 1)
        if len(body) > MAX_BYTES:
            raise Unavailable("answer too large")
        data = json.loads(body)
        if not isinstance(data, dict):
            raise Unavailable("unexpected answer")
        return parse(data)
    except urllib.error.HTTPError as error:
        # Hugging Face answers 401 for names that do not exist. A 403 can be a block or a limit, so it is
        # not remembered as "not found".
        if error.code in (401, 404):
            return {"status": "not-found"}
        raise (RateLimited if error.code == 429 else Unavailable)(f"HTTP {error.code}") from None
    except (OSError, ValueError, RecursionError, http.client.HTTPException) as error:
        raise Unavailable(type(error).__name__) from None


def cache_file() -> Path | None:
    """Where answers are kept, or None when there is no usable place (then nothing is cached)."""
    try:
        folder = os.environ.get("AIMANIFEST_CACHE_DIR")
        if not folder:
            base = os.environ.get("LOCALAPPDATA") if os.name == "nt" else os.environ.get("XDG_CACHE_HOME")
            folder = Path(base) / "aimanifest" if base else Path.home() / ".cache" / "aimanifest"
        return Path(folder) / "huggingface-v2.json"  # change the number when the stored fields change
    except (RuntimeError, OSError, KeyError):  # no home folder
        return None


def _valid(info) -> dict | None:
    """A cached answer, checked again as carefully as a fresh one: the file may have been edited."""
    if not isinstance(info, dict):
        return None
    if info.get("status") == "not-found":
        return {"status": "not-found"}
    if info.get("status") != "found":
        return None
    sha, link = _text(info.get("sha")), _text(info.get("licenseLink"))
    custom = info.get("custom") is True
    return {"status": "found", "id": _text(info.get("id")), "license": _text(info.get("license")),
            "custom": custom, "licenseLink": link if custom and link and LINK.fullmatch(link) else None,
            "sha": sha if sha and SHA.fullmatch(sha) else None, "gated": info.get("gated") is True,
            "baseModels": _texts(info.get("baseModels")) if isinstance(info.get("baseModels"), list) else []}


def _load_cache(path: Path | None, now: float) -> dict:
    if path is None:
        return {}
    try:
        stored = json.loads(path.read_text(encoding="utf-8"))
        cache = {}
        for name, item in stored.items():
            try:
                info, at = _valid(item["info"]), item["at"]
                if (info and isinstance(name, str) and isinstance(at, (int, float)) and not isinstance(at, bool)
                        and 0 <= now - at < KEEP[info["status"]]):
                    cache[name] = {"at": at, "info": info}
            except (KeyError, TypeError, AttributeError):
                continue  # one damaged entry does not cost the others
        return cache
    except (OSError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        return {}  # a missing or damaged cache is simply rebuilt


def _save_cache(path: Path | None, cache: dict):
    """Write through a temporary file of its own, so two runs at once cannot leave a half-written cache."""
    if path is None:
        return
    temporary = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        handle, temporary = tempfile.mkstemp(dir=path.parent, prefix="huggingface-", suffix=".tmp")
        with os.fdopen(handle, "w", encoding="utf-8") as stream:
            json.dump(cache, stream)
        os.replace(temporary, path)
        temporary = None
    except (OSError, ValueError):
        pass  # the cache only saves time
    finally:
        if temporary:
            try:
                os.unlink(temporary)
            except OSError:
                pass


def lookup(names: list[str], ask=fetch, path: Path | None = None, now: float | None = None,
           report: dict | None = None):
    """Return ({name: info}, reason) where reason says why some names could not be checked.

    When `report` is given it is filled in with "sent" (names asked of huggingface.co) and "cached" (names
    answered from the saved answers).
    """
    path, now = path or cache_file(), time.time() if now is None else now
    cache = _load_cache(path, now)
    answers = {name: cache[name]["info"] for name in names if name in cache}
    counts = {"sent": 0, "cached": len(answers)}
    waiting = [n for n in dict.fromkeys(names)
               if n not in answers and MODEL_ID.fullmatch(n) and ".." not in n]
    reason = "too many names for one run; run again in a few minutes" if len(waiting) > MAX_REQUESTS else None
    lock, stop, failures = threading.Lock(), threading.Event(), [0]

    def one(name):
        nonlocal reason
        if stop.is_set():
            return
        with lock:
            counts["sent"] += 1
        try:
            info = ask(name)
        except Unavailable as error:
            with lock:
                failures[0] += 1
                if isinstance(error, RateLimited):
                    reason = "Hugging Face asked us to slow down; run again in a few minutes"
                    stop.set()
                else:
                    reason = reason or f"Hugging Face could not be reached ({error})"
                    if failures[0] >= GIVE_UP_AFTER:
                        stop.set()
            return
        with lock:
            failures[0] = 0
            answers[name] = info
            cache[name] = {"at": now, "info": info}

    pool = ThreadPoolExecutor(WORKERS)
    try:
        list(pool.map(one, waiting[:MAX_REQUESTS]))
    except BaseException:  # Ctrl-C: do not let the queued requests run
        stop.set()
        raise
    finally:
        pool.shutdown(wait=True, cancel_futures=True)
    _save_cache(path, cache)
    if report is not None:
        report.update(counts)
    return answers, reason


def enrich(result: ScanResult, **options):
    """Add Hugging Face details to the scan result."""
    components = [c for c in result.components if c.provider == "hf-style"]
    report = {}
    answers, reason = lookup([c.id for c in components], report=report, **options)
    for component in components:
        component.info = answers.get(component.id, {"status": "unchecked"})
    versions = {c.id: c.info["sha"] for c in components if c.info.get("sha")}
    for finding in result.findings:
        if finding.rule == "unpinned-model" and finding.model in versions:
            finding.note = f"current version {versions[finding.model]}"
    result.findings = sorted(result.findings + licenses.check(components), key=order)
    count = {status: sum(c.info["status"] == status for c in components)
             for status in ("found", "not-found", "unchecked")}
    note = f"Hugging Face: {count['found']} of {len(components)} huggingface name(s) found"
    if count["not-found"]:
        note += f", {count['not-found']} not found or private"
    if count["unchecked"]:
        note += f", {count['unchecked']} not checked" + (f": {reason}" if reason else "")
    note += (f". Sent to huggingface.co: {report['sent']} name(s); answered from the local cache: "
             f"{report['cached']}")
    result.online_note = note + "."
