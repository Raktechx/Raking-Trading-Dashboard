"""Atomic private research batches via GitHub's Git Data API.

The previous private-only storage client remains the trust boundary: reviewed
manual workflow, fixed repo and branch, exact same-run marker, fresh private
metadata before each API operation, and no redirects or response logs.

A batch constructs immutable blobs/tree/commit off the observed private HEAD,
verifies all intended file bytes, then advances main using a non-forced ref
update. The single cursor is the only mutable path within a batch; the rest
are immutable. Readers see either the old checkpoint or the complete batch.
"""
from __future__ import annotations

import base64
import csv
import gzip
import hashlib
import io
import json
from typing import Iterable

from .backtest_private_store import (
    MAX_CONTENT, MAX_UNCOMPRESSED, SHA_RE, PrivateStore, StoreError,
    _git_blob_sha, _json_bytes, _path, _shard_meta,
)


MAX_FILES = 64
MAX_BATCH_BYTES = 8 * 1024 * 1024
REF = "refs/heads/main"


def json_bytes(value: dict) -> bytes:
    """Use the existing deterministic private manifest serialization."""
    return _json_bytes(value)


def shard_bytes(rows: Iterable[dict], fieldnames: Iterable[str]) -> tuple[bytes, dict]:
    """Format a bounded deterministic gzip shard without any storage/network IO."""
    fields = tuple(fieldnames)
    if not fields or len(set(fields)) != len(fields):
        raise StoreError("invalid shard fields")
    try:
        buffer = io.StringIO(newline="")
        writer = csv.DictWriter(buffer, fieldnames=fields, lineterminator="\n",
                                extrasaction="raise")
        writer.writeheader()
        writer.writerows(rows)
        raw = buffer.getvalue().encode("utf-8")
    except (TypeError, ValueError, UnicodeError, csv.Error):
        raise StoreError("invalid shard rows") from None
    if len(raw) > MAX_UNCOMPRESSED:
        raise StoreError("shard exceeds uncompressed content limit")
    out = io.BytesIO()
    with gzip.GzipFile(fileobj=out, mode="wb", filename="", mtime=0) as stream:
        stream.write(raw)
    data = out.getvalue()
    if len(data) > MAX_CONTENT:
        raise StoreError("shard exceeds compressed content limit")
    return data, _shard_meta(data)


def _sha(value) -> str:
    if not isinstance(value, str) or not SHA_RE.fullmatch(value):
        raise StoreError("invalid private Git object identity")
    return value


def _json_object(data: bytes) -> dict:
    def unique(pairs):
        result = {}
        for key, value in pairs:
            if key in result:
                raise StoreError("duplicate private manifest key")
            result[key] = value
        return result

    try:
        value = json.loads(data.decode("utf-8"), object_pairs_hook=unique)
        # Canonicalize, rejecting NaN, infinities and other invalid values.
        _json_bytes(value)
        return value
    except (TypeError, ValueError, UnicodeError, RecursionError):
        raise StoreError("invalid batch manifest") from None


def _file_meta(data: bytes) -> dict:
    return {
        "sha256": hashlib.sha256(data).hexdigest(),
        "bytes": len(data),
        "blob_sha": _git_blob_sha(data),
    }


class BatchStore(PrivateStore):
    """One atomic, nonforced commit for bounded immutable files + one cursor."""

    def _get_git(self, suffix: str) -> dict:
        self.check_private()
        return self._request("GET", suffix)

    def _write_git(self, method: str, suffix: str, payload: dict) -> dict:
        # POST/PATCH are deliberately never retried by the parent client. An
        # ambiguous update is a failed run; next run reconciles from HEAD.
        self.check_private()
        return self._request(method, suffix, payload=payload)

    @staticmethod
    def _parse_ref(value: dict) -> str:
        obj = value.get("object")
        if (value.get("ref") != REF or not isinstance(obj, dict)
                or obj.get("type") != "commit"):
            raise StoreError("invalid private branch reference")
        return _sha(obj.get("sha"))

    def _head(self) -> str:
        return self._parse_ref(self._get_git("/git/ref/heads/main"))

    def _commit_info(self, commit_sha: str) -> tuple[str, tuple[str, ...]]:
        result = self._get_git("/git/commits/" + _sha(commit_sha))
        return self._parse_commit(result, commit_sha)

    @staticmethod
    def _parse_commit(result: dict, commit_sha: str) -> tuple[str, tuple[str, ...]]:
        tree = result.get("tree")
        parents = result.get("parents")
        if (result.get("sha") != commit_sha or not isinstance(tree, dict)
                or not isinstance(parents, list) or not all(isinstance(p, dict) for p in parents)):
            raise StoreError("invalid private commit metadata")
        return _sha(tree.get("sha")), tuple(_sha(p.get("sha")) for p in parents)

    def _tree(self, tree_sha: str, cache: dict) -> dict:
        if tree_sha in cache:
            return cache[tree_sha]
        value = self._get_git("/git/trees/" + _sha(tree_sha))
        tree = value.get("tree")
        if (value.get("sha") != tree_sha or value.get("truncated") is not False
                or not isinstance(tree, list) or len(tree) > 100000):
            raise StoreError("incomplete private Git tree")
        entries = {}
        for item in tree:
            if not isinstance(item, dict):
                raise StoreError("invalid private tree entry")
            name = item.get("path")
            if not isinstance(name, str) or not name or "/" in name or name in entries:
                raise StoreError("invalid private tree entry")
            entries[name] = item
        cache[tree_sha] = entries
        return entries

    def _lookup(self, root_tree: str, path: str, cache: dict) -> str | None:
        parts = _path(path).split("/")
        tree_sha = root_tree
        for i, part in enumerate(parts):
            row = self._tree(tree_sha, cache).get(part)
            if row is None:
                return None
            if i < len(parts) - 1:
                if row.get("type") != "tree" or row.get("mode") != "040000":
                    raise StoreError("private path collides with a non-directory")
                tree_sha = _sha(row.get("sha"))
            else:
                if row.get("type") != "blob" or row.get("mode") != "100644":
                    raise StoreError("private file path collides with non-regular file")
                return _sha(row.get("sha"))
        raise StoreError("invalid private path")

    def _read_blob(self, sha: str) -> bytes:
        data = self._get_git("/git/blobs/" + _sha(sha))
        size = data.get("size")
        content = data.get("content")
        if (data.get("sha") != sha or data.get("encoding") != "base64"
                or type(size) is not int or not 0 <= size <= MAX_CONTENT
                or not isinstance(content, str)):
            raise StoreError("invalid private Git blob metadata")
        encoded = "".join(content.split())
        if len(encoded) > (MAX_CONTENT + 2) // 3 * 4:
            raise StoreError("private Git blob exceeds limit")
        try:
            raw = base64.b64decode(encoded, validate=True)
        except (TypeError, ValueError):
            raise StoreError("invalid private Git blob") from None
        if len(raw) != size or _git_blob_sha(raw) != sha:
            raise StoreError("private Git blob integrity mismatch")
        return raw

    def _verify_tree_files(self, tree: str, files: dict[str, bytes],
                           cache: dict) -> dict:
        metadata = {}
        # A repeated digest within a batch need only be read back once.
        seen = {}
        for path, data in files.items():
            meta = _file_meta(data)
            blob = self._lookup(tree, path, cache)
            if blob != meta["blob_sha"]:
                raise StoreError("private batch tree readback mismatch")
            if blob not in seen:
                seen[blob] = self._read_blob(blob)
            if seen[blob] != data:
                raise StoreError("private batch blob readback mismatch")
            metadata[path] = meta
        return metadata

    def commit_batch(self, files: dict[str, bytes], *, cursor_path: str,
                     expected_cursor: dict | None) -> dict:
        """Atomically commit one cursor and immutable research objects.

        Cursor comparison uses canonical JSON so integer/bool and other type
        changes cannot be mistaken for equality. All planned files are
        validated before any mutation; existing immutable bytes must match.
        The public caller receives only SHA/hash metadata, not data contents.
        """
        cursor_path = _path(cursor_path)
        if (not cursor_path.endswith(".json") or not isinstance(files, dict)
                or cursor_path not in files or not 1 <= len(files) <= MAX_FILES):
            raise StoreError("invalid private batch")
        expected = _json_bytes(expected_cursor) if expected_cursor is not None else None
        prefix = cursor_path.rpartition("/")[0] + "/"
        bounded = {}
        total = 0
        for path, data in files.items():
            path = _path(path)
            if not path.startswith(prefix) or not isinstance(data, bytes) or len(data) > MAX_CONTENT:
                raise StoreError("invalid private batch file")
            total += len(data)
            if total > MAX_BATCH_BYTES:
                raise StoreError("private batch exceeds content limit")
            if path.endswith(".json"):
                _json_object(data)
            else:
                _shard_meta(data)
            bounded[path] = data
        if any(q.startswith(p + "/") for p in bounded for q in bounded if p != q):
            raise StoreError("private batch file path collision")

        # Fresh successful proof from this dispatch, including a live privacy
        # check, before any Git Data operation.
        self.require_marker(same_run=True)
        before = self._head()
        base_tree, _ = self._commit_info(before)
        tree_cache: dict = {}
        cursor_sha = self._lookup(base_tree, cursor_path, tree_cache)
        current = None if cursor_sha is None else _json_bytes(
            _json_object(self._read_blob(cursor_sha)))
        if current != expected:
            raise StoreError("private checkpoint changed; reload before retry")

        # Validate every immutable target before creating any object. Same
        # content may be reused, but a different immutable entry cannot be
        # overwritten and no path may resolve to a symlink/submodule.
        changed = []
        for path, data in sorted(bounded.items()):
            previous_sha = self._lookup(base_tree, path, tree_cache)
            wanted_sha = _git_blob_sha(data)
            if previous_sha == wanted_sha:
                # Defend exact byte equality as well as Git SHA-1 equality.
                if self._read_blob(previous_sha) != data:
                    raise StoreError("private immutable byte mismatch")
                continue
            if path != cursor_path and previous_sha is not None:
                raise StoreError("private immutable batch file differs")
            changed.append((path, data, wanted_sha))

        if not changed:
            metadata = self._verify_tree_files(base_tree, bounded, tree_cache)
            if self._head() != before:
                raise StoreError("private branch changed during verification")
            return {"commit_sha": before, "files": metadata}

        entries = []
        for path, data, wanted_sha in changed:
            entry = {"path": path, "mode": "100644", "type": "blob"}
            if path.endswith(".json"):
                # Inline UTF-8 JSON avoids a separate blob POST per manifest.
                entry["content"] = data.decode("utf-8")
            else:
                result = self._write_git("POST", "/git/blobs", {
                    "content": base64.b64encode(data).decode("ascii"),
                    "encoding": "base64",
                })
                if result.get("sha") != wanted_sha:
                    raise StoreError("private Git blob creation mismatch")
                entry["sha"] = wanted_sha
            entries.append(entry)

        new_tree = _sha(self._write_git("POST", "/git/trees", {
            "base_tree": base_tree,
            "tree": entries,
        }).get("sha"))
        # Verify actual persisted new tree and all blob contents before
        # exposing a commit/ref; cursor and data must match byte-for-byte.
        metadata = self._verify_tree_files(new_tree, bounded, tree_cache)
        commit = self._write_git("POST", "/git/commits", {
            "message": "Save private research data batch",
            "tree": new_tree,
            "parents": [before],
        })
        after = _sha(commit.get("sha"))
        if self._parse_commit(commit, after) != (new_tree, (before,)):
            raise StoreError("private Git commit creation mismatch")
        if self._commit_info(after) != (new_tree, (before,)):
            raise StoreError("private Git commit readback mismatch")

        # GitHub's ref API has no expected-old-SHA CAS field; re-read the
        # exact old head immediately before the non-forced update. A normal
        # concurrent forward commit cannot fast-forward to this sibling.
        # No force update; ambiguous/failing PATCH stops this run.
        if self._head() != before:
            raise StoreError("private branch changed; reload before retry")
        updated = self._write_git("PATCH", "/git/refs/heads/main", {
            "sha": after, "force": False,
        })
        if self._parse_ref(updated) != after or self._head() != after:
            raise StoreError("private Git reference readback mismatch")
        if self._commit_info(after) != (new_tree, (before,)):
            raise StoreError("private published commit readback mismatch")
        return {"commit_sha": after, "files": metadata}
