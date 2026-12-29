"""#176: private-only research download storage.

All network operations use the fixed GitHub API target. No token, response
body, or market row is logged. Only manually dispatched Actions may construct
a client. No public checkout, local data file, or artifact is used.
"""
from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import io
import json
import os
import re
import time
import zlib
from datetime import date
from typing import Any, Iterable
from urllib.parse import quote

import requests


REPO = "Raktechx/Raking-Data-Private"
BRANCH = "main"
BASE = "https://api.github.com/repos/" + REPO
PREFIX = "backtest-data/"
MARKER = "README.backtest-data-check.md"
MARKER_RE = re.compile(
    rb"# Raking backtest private-storage check\n"
    rb"Schema: 1\nRun: [0-9]{1,24}\nAttempt: [0-9]{1,12}\n"
)
MAX_CONTENT = 700 * 1024
MAX_UNCOMPRESSED = 32 * 1024 * 1024
SHA_RE = re.compile(r"[0-9a-f]{40}")
HASH_RE = re.compile(r"[0-9a-f]{64}")
PATH_PART = re.compile(r"[A-Za-z0-9_.-]{1,120}")
# Scope the recovery to newly created immutable index-option discovery pages.
# Their generation is tied to the current run/attempt and a monotonic nonce.
INDEX_PLAN_PAGE = re.compile(
    r"backtest-data/v1/index_options/plans/[0-9]{5}-"
    r"(?P<run>[0-9]{1,24})-(?P<attempt>[0-9]{1,12})-[0-9]{1,24}/[0-9]{5}\.json"
)
PLAN_READBACK_DELAY_SECONDS = 1.0
DATE_FIELDS = ("ts", "timestamp", "date", "day")


class StoreError(RuntimeError):
    """A storage failure with optional, separately allowlisted diagnostics."""

    def __init__(self, message: str, *, code: str = "", http_status: int | None = None):
        super().__init__(message)
        self.code = code
        self.http_status = http_status


def check_diagnostic(error: StoreError) -> str:
    """Return only fixed labels and a bounded numeric HTTP status.

    Never interpolate the exception message, request, response, or token.
    Check mode emits only its existing categories; download mode additionally
    uses allowlisted storage operation categories.
    """
    labels = {
        "storage_budget_low": "private storage API budget low; retry after cooldown",
        "credential_missing": "secret missing or empty",
        "credential_whitespace": "secret has surrounding whitespace",
        "repo_identity": "repository identity mismatch",
        "repo_privacy": "repository not private",
        "repo_branch": "default branch not main",
        "run_identity": "invalid workflow identity",
        "marker_collision": "unrelated marker exists",
        "marker_readback": "marker write readback failed",
    }
    stages = {
        "repo_metadata": "GitHub repository metadata",
        "marker_read": "marker read",
        "marker_write": "marker write",
        "storage_read": "private storage read",
        "storage_write": "private storage write",
        "storage_git_read": "private Git object read",
        "storage_git_write": "private Git object write",
        "storage_rate_limit": "private storage rate limit",
    }
    code = error.code
    if type(code) is str:
        if code in labels:
            return labels[code]
        if code in stages:
            status = error.http_status
            if type(status) is int and 100 <= status <= 599:
                return f"{stages[code]} failed (HTTP {status})"
            return f"{stages[code]} request failed"
    return "private storage verification failed"


class _AmbiguousWrite(StoreError):
    """A transient failure may have occurred after the server committed."""


def _path(path: str, *, marker: bool = False) -> str:
    if marker and path == MARKER:
        return path
    if not isinstance(path, str) or not path.startswith(PREFIX) or len(path) > 500:
        raise StoreError("invalid private storage path")
    parts = path.split("/")
    if (len(parts) < 2 or any(p.startswith(".") or not PATH_PART.fullmatch(p)
                             for p in parts)
            or not path.endswith((".json", ".csv.gz"))):
        raise StoreError("invalid private storage path")
    return path


def _git_blob_sha(data: bytes) -> str:
    header = b"blob " + str(len(data)).encode("ascii") + b"\x00"
    return hashlib.sha1(header + data).hexdigest()  # Git's content-addressing format.


def _json_bytes(value: dict) -> bytes:
    if not isinstance(value, dict):
        raise StoreError("manifest must be a JSON object")
    try:
        return (json.dumps(value, ensure_ascii=False, sort_keys=True, allow_nan=False,
                           separators=(",", ":")) + "\n").encode("utf-8")
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise StoreError("invalid manifest") from None


def _row_dates(rows: Iterable[dict], field: str) -> tuple[int, str | None, str | None]:
    dates: list[str] = []
    for row in rows:
        try:
            raw = str(row[field])
            iso = date.fromisoformat(raw[:10]).isoformat()
        except (TypeError, KeyError, ValueError):
            raise StoreError("invalid shard row date") from None
        dates.append(iso)
    return len(dates), min(dates, default=None), max(dates, default=None)


def _shard_meta(data: bytes) -> dict:
    try:
        with gzip.GzipFile(fileobj=io.BytesIO(data), mode="rb") as stream:
            raw = stream.read(MAX_UNCOMPRESSED + 1)
        if len(raw) > MAX_UNCOMPRESSED:
            raise StoreError("shard decompression exceeds limit")
        reader = csv.DictReader(io.StringIO(raw.decode("utf-8"), newline=""))
        fields = reader.fieldnames or ()
        if len(set(fields)) != len(fields):
            raise StoreError("invalid shard headers")
        field = next((f for f in DATE_FIELDS if f in fields), None)
        if field is None:
            raise StoreError("shard date field missing")
        rows = list(reader)
        if any(None in row or any(v is None for v in row.values()) for row in rows):
            raise StoreError("invalid shard row")
        count, first, last = _row_dates(rows, field)
    except (OSError, EOFError, UnicodeError, csv.Error, ValueError, zlib.error):
        raise StoreError("malformed shard") from None
    return {
        "sha256": hashlib.sha256(data).hexdigest(), "rows": count,
        "first_date": first, "last_date": last, "bytes": len(data),
    }


class PrivateStore:
    """Small immutable data shards and optimistic manifest updates.

    This is intentionally not a general GitHub client. Branch, repository, path
    namespace, actions event, and endpoint host are restricted. Each read and
    each write independently checks the live repository metadata. A valid
    marker is required prior to data/manifest access.
    """

    def __init__(self, token: str | None, branch: str = BRANCH,
                 session: requests.Session | None = None):
        if (os.environ.get("GITHUB_ACTIONS") != "true"
                or os.environ.get("GITHUB_EVENT_NAME") != "workflow_dispatch"
                or os.environ.get("GITHUB_REF") != "refs/heads/main"
                or os.environ.get("GITHUB_REPOSITORY", "").lower()
                    != "raktechx/raking-trading-dashboard"):
            raise StoreError("manual GitHub Actions run required")
        if branch != BRANCH:
            raise StoreError("invalid private data branch")
        if not isinstance(token, str) or not token.strip():
            raise StoreError("private store credential unavailable", code="credential_missing")
        if token != token.strip():
            raise StoreError("private store credential unavailable", code="credential_whitespace")
        self._session = session if session is not None else requests.Session()
        if session is None:
            self._session.trust_env = False
        self._headers = {
            "Authorization": "Bearer " + token,
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        self._marker_verified = False
        # Observed core quota within this dispatch, never published or queried
        # separately. Keep the lower count if parallel usage/reset is unclear.
        self._core_remaining: int | None = None
        self._rate_limited = False

    def require_api_budget(self, reserve: int) -> None:
        """Stop before a new atomic batch if the observed budget is low."""
        if self._rate_limited or self._core_remaining == 0:
            raise StoreError("private storage rate limit", code="storage_rate_limit")
        if self._core_remaining is not None and self._core_remaining < reserve:
            raise StoreError("private storage API budget low", code="storage_budget_low")

    def _observe_api_budget(self, response) -> None:
        raw = response.headers.get("X-RateLimit-Remaining")
        resource = response.headers.get("X-RateLimit-Resource")
        if (resource in (None, "core") and isinstance(raw, str)
                and re.fullmatch(r"[0-9]{1,9}", raw)):
            value = int(raw)
            self._core_remaining = (value if self._core_remaining is None
                                    else min(value, self._core_remaining))

    def _request(self, method: str, suffix: str = "", *, params: dict | None = None,
                 payload: dict | None = None, missing_ok: bool = False) -> Any:
        # Only known endpoints can reach this helper. URL is fixed to HTTPS.
        # PUT is never blindly retried: an ambiguous write is recovered by a
        # fresh verified read in _put instead.
        diagnostic_stage = (
            "repo_metadata" if method == "GET" and suffix == "" else
            "marker_read" if method == "GET" and suffix == "/contents/" + MARKER else
            "marker_write" if method == "PUT" and suffix == "/contents/" + MARKER else
            "storage_read" if method == "GET" and suffix.startswith("/contents/") else
            "storage_write" if method == "PUT" and suffix.startswith("/contents/") else
            "storage_git_read" if method == "GET" and suffix.startswith("/git/") else
            "storage_git_write" if method in ("POST", "PATCH") and suffix.startswith("/git/") else ""
        )
        attempts = 3 if method == "GET" else 1
        for attempt in range(attempts):
            self.require_api_budget(1)
            try:
                response = self._session.request(
                    method, BASE + suffix, headers=self._headers, params=params,
                    json=payload, timeout=(10, 30), allow_redirects=False,
                )
            except requests.RequestException:
                if attempt + 1 < attempts:
                    time.sleep(0.5 * 2 ** attempt)
                    continue
                raise (_AmbiguousWrite if method == "PUT" else StoreError)(
                    "private store network failure", code=diagnostic_stage) from None
            status = response.status_code
            self._observe_api_budget(response)
            # Do not cap GitHub's Retry-After/reset at a few seconds and then
            # send another request. A new dispatch after cooldown must recheck
            # the private destination and reload the authoritative cursor.
            rate_limited = status == 429 or (status == 403 and (
                response.headers.get("X-RateLimit-Remaining") == "0"
                or response.headers.get("Retry-After") is not None))
            if rate_limited:
                self._rate_limited = True
                raise StoreError("private storage rate limit (HTTP %s)" % int(status),
                                 code="storage_rate_limit", http_status=int(status))
            if status == 404 and missing_ok:
                return None
            if status in (200, 201):
                try:
                    value = response.json()
                except (TypeError, ValueError):
                    raise StoreError("invalid private store response") from None
                if not isinstance(value, dict):
                    raise StoreError("invalid private store response")
                return value
            retryable = status in (408, 500, 502, 503, 504)
            if retryable and attempt + 1 < attempts:
                try:
                    delay = float(response.headers.get("Retry-After", 1.0 * 2 ** attempt))
                except (TypeError, ValueError):
                    delay = 1.0 * 2 ** attempt
                time.sleep(min(10.0, max(0.0, delay)))
                continue
            # Do not expose bodies, response URLs, headers, or tokens.
            raise (_AmbiguousWrite if method == "PUT" and retryable else StoreError)(
                "private store request failed (HTTP %s)" % int(status),
                code=diagnostic_stage, http_status=int(status))
        raise StoreError("private store request failed")

    def check_private(self) -> None:
        metadata = self._request("GET")
        code = None
        if metadata.get("full_name") != REPO:
            code = "repo_identity"
        elif metadata.get("private") is not True or metadata.get("visibility") != "private":
            code = "repo_privacy"
        elif metadata.get("default_branch") != BRANCH:
            code = "repo_branch"
        if code is not None:
            self._marker_verified = False
            raise StoreError("private data repository verification failed", code=code)

    def _read(self, path: str, *, marker: bool = False) -> tuple[bytes, str] | None:
        path = _path(path, marker=marker)
        self.check_private()
        value = self._request("GET", "/contents/" + quote(path, safe="/"),
                              params={"ref": BRANCH}, missing_ok=True)
        if value is None:
            return None
        try:
            sha = value["sha"]
            size = value["size"]
            if (value.get("type") != "file" or value.get("path") != path
                    or value.get("encoding") != "base64"
                    or not isinstance(sha, str) or not SHA_RE.fullmatch(sha)
                    or type(size) is not int or not 0 <= size <= MAX_CONTENT
                    or not isinstance(value.get("content"), str)):
                raise StoreError("invalid private file metadata")
            encoded = "".join(value["content"].split())
            if len(encoded) > (MAX_CONTENT + 2) // 3 * 4:
                raise StoreError("private file exceeds content limit")
            data = base64.b64decode(encoded, validate=True)
            if len(data) != size or _git_blob_sha(data) != sha:
                raise StoreError("private file integrity mismatch")
            return data, sha
        except (KeyError, TypeError, ValueError):
            raise StoreError("invalid private file response") from None

    def _put(self, path: str, data: bytes, prior_sha: str | None,
             *, marker: bool = False, immutable: bool = False) -> None:
        path = _path(path, marker=marker)
        if not isinstance(data, bytes) or len(data) > MAX_CONTENT:
            raise StoreError("private content exceeds limit")
        if prior_sha is not None and not SHA_RE.fullmatch(prior_sha):
            raise StoreError("invalid private file revision")
        body = {
            "message": "Verify private backtest storage" if marker else "Save research checkpoint",
            "content": base64.b64encode(data).decode("ascii"),
            "branch": BRANCH,
        }
        if prior_sha is not None:
            body["sha"] = prior_sha
        self.check_private()  # Immediately before EACH write, including updates.
        try:
            written = self._request("PUT", "/contents/" + quote(path, safe="/"), payload=body)
        except _AmbiguousWrite:
            # Never mask denied write / invalid marker checks: only an actual
            # changed blob can reconcile an otherwise ambiguous PUT result.
            if marker or prior_sha == _git_blob_sha(data):
                raise
            observed = self._read(path, marker=marker)
            if observed is not None and observed[0] == data:
                return
            raise
        observed = self._read(path, marker=marker)
        plan = INDEX_PLAN_PAGE.fullmatch(path)
        if (observed is None and not marker and immutable and prior_sha is None
                and plan and plan["run"] == os.environ.get("GITHUB_RUN_ID")
                and plan["attempt"] == os.environ.get("GITHUB_RUN_ATTEMPT")):
            # A successful Contents PUT may precede visibility on the branch.
            # Only accept its exact acknowledgement as permission to read
            # once more; never repeat the PUT or retry mismatched bytes.
            content = written.get("content")
            if (isinstance(content, dict) and content.get("path") == path
                    and content.get("sha") == _git_blob_sha(data)):
                self.require_api_budget(2)  # repository metadata + contents
                time.sleep(PLAN_READBACK_DELAY_SECONDS)
                observed = self._read(path, marker=marker)
        if observed is None or observed[0] != data:
            raise StoreError("private write readback failed", code="marker_readback" if marker else "")

    @staticmethod
    def _run_marker() -> bytes:
        run = os.environ.get("GITHUB_RUN_ID", "")
        attempt = os.environ.get("GITHUB_RUN_ATTEMPT", "")
        if not re.fullmatch(r"[0-9]{1,24}", run) or not re.fullmatch(r"[0-9]{1,12}", attempt):
            raise StoreError("invalid workflow run identity", code="run_identity")
        return (f"# Raking backtest private-storage check\nSchema: 1\n"
                f"Run: {run}\nAttempt: {attempt}\n").encode("ascii")

    def safe_check(self) -> None:
        """Prove this dispatch token has private write access, using only a marker."""
        self._marker_verified = False
        data = self._run_marker()
        previous = self._read(MARKER, marker=True)
        if previous and not MARKER_RE.fullmatch(previous[0]):
            raise StoreError("unrelated marker file exists", code="marker_collision")
        # Always try PUT, even for a repeat of the same attempt. A valid old
        # marker cannot prove that a replacement token still has write access.
        self._put(MARKER, data, previous[1] if previous else None, marker=True)
        self._marker_verified = True

    def require_marker(self, *, same_run: bool = False) -> None:
        self._marker_verified = False
        observed = self._read(MARKER, marker=True)
        if observed is None or not MARKER_RE.fullmatch(observed[0]):
            raise StoreError("private storage safe check required")
        if same_run and observed[0] != self._run_marker():
            raise StoreError("current workflow safe check required")
        self._marker_verified = True

    def _require_checked(self) -> None:
        if not self._marker_verified:
            raise StoreError("private storage safe check required")

    def read_bytes(self, path: str) -> bytes | None:
        self._require_checked()
        observed = self._read(path)
        return observed[0] if observed else None

    def read_json(self, path: str) -> dict | None:
        if not _path(path).endswith(".json"):
            raise StoreError("invalid manifest path")
        data = self.read_bytes(path)
        if data is None:
            return None
        try:
            obj = json.loads(data)
            if not isinstance(obj, dict):
                raise StoreError("invalid manifest")
            return obj
        except (TypeError, ValueError, UnicodeError, RecursionError):
            raise StoreError("invalid manifest") from None

    def write_json(self, path: str, obj: dict, *, immutable: bool = False) -> None:
        self._require_checked()
        if not _path(path).endswith(".json"):
            raise StoreError("invalid manifest path")
        data = _json_bytes(obj)
        prior = self._read(path)
        if prior:
            if prior[0] == data:
                return
            if immutable:
                raise StoreError("immutable private manifest differs")
        self._put(path, data, prior[1] if prior else None, immutable=immutable)

    def write_shard(self, path: str, rows: Iterable[dict],
                    fieldnames: Iterable[str]) -> dict:
        """Make deterministic CSV.gz; never overwrite different shard contents."""
        self._require_checked()
        if not _path(path).endswith(".csv.gz"):
            raise StoreError("invalid shard path")
        fields = tuple(fieldnames)
        if not fields or len(set(fields)) != len(fields):
            raise StoreError("invalid shard fields")
        buffer = io.StringIO(newline="")
        try:
            writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n",
                                    extrasaction="raise")
            writer.writeheader()
            writer.writerows(rows)
            raw = buffer.getvalue().encode("utf-8")
        except (TypeError, ValueError, UnicodeError, csv.Error):
            raise StoreError("invalid shard rows") from None
        if len(raw) > MAX_UNCOMPRESSED:
            raise StoreError("shard exceeds uncompressed content limit")
        # Gzip header timestamp fixed for resumable byte-identical checks.
        out = io.BytesIO()
        with gzip.GzipFile(fileobj=out, mode="wb", filename="", mtime=0) as stream:
            stream.write(raw)
        data = out.getvalue()
        if len(data) > MAX_CONTENT:
            raise StoreError("shard exceeds compressed content limit")
        meta = _shard_meta(data)
        prior = self._read(path)
        if prior:
            if prior[0] != data:
                raise StoreError("immutable private shard differs")
        else:
            self._put(path, data, None)
        return meta

    def verify_shard(self, path: str, expected: dict | str) -> bool:
        self._require_checked()
        if not _path(path).endswith(".csv.gz"):
            raise StoreError("invalid shard path")
        digest = expected.get("sha256") if isinstance(expected, dict) else expected
        if not isinstance(digest, str) or not HASH_RE.fullmatch(digest):
            raise StoreError("invalid shard digest")
        data = self.read_bytes(path)
        if data is None:
            return False
        actual = _shard_meta(data)
        if digest != actual["sha256"]:
            return False
        if isinstance(expected, dict):
            return all(expected.get(k) == actual[k] for k in
                       ("rows", "first_date", "last_date", "bytes") if k in expected)
        return True
