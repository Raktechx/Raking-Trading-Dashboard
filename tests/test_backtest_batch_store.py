"""Offline Git Data API transaction model: no real credentials or network."""
from __future__ import annotations

import base64
import hashlib
import json

import pytest
import requests

from raking import backtest_batch_store as batch
from raking import backtest_private_store as private


class Reply:
    def __init__(self, status, data=None):
        self.status_code = status
        self.headers = {}
        self.data = data

    def json(self):
        return self.data


def oid(kind, value):
    return hashlib.sha1(kind.encode() + b":" + json.dumps(value, sort_keys=True).encode()).hexdigest()


class GitAPI:
    """A memory-only Git object/ref model with failure injection."""
    def __init__(self):
        self.calls = []
        self.blobs = {}
        self.trees = {}
        self.flat_trees = {}
        self.commits = {}
        self.private = True
        self.visibility = "private"
        self.full_name = private.REPO
        self.branch = "main"
        self.bad_blob = False
        self.truncated = False
        self.conflict_before_patch = False
        self.conflict_at_patch = False
        self.patch_timeout = False
        self.patch_status = 200
        self.deny_suffix = None
        self.deny_write_privacy_suffix = None
        self.last_metadata_private = True
        self.next_metadata_private = True
        self.counts = {}
        self.patch_count = 0
        self.fail_if_write = False
        self.marker = b"# Raking backtest private-storage check\nSchema: 1\nRun: 123\nAttempt: 1\n"
        self.head = self.add_commit(self.build_tree({"unrelated.txt": self.add_blob(b"keep")}), [])

    def add_blob(self, data):
        sha = private._git_blob_sha(data)
        self.blobs[sha] = data
        return sha

    def build_tree(self, files):
        def subtree(rows):
            children = {}
            for path, blob in rows.items():
                part, sep, rest = path.partition("/")
                if sep:
                    children.setdefault(part, {})[rest] = blob
                else:
                    children[part] = blob
            tree = []
            for path, obj in sorted(children.items()):
                if isinstance(obj, dict):
                    row = dict(path=path, type="tree", mode="040000", sha=subtree(obj))
                else:
                    row = dict(path=path, type="blob", mode="100644", sha=obj)
                tree.append(row)
            sha = oid("tree", tree)
            self.trees[sha] = tree
            return sha
        root = subtree(files)
        self.flat_trees[root] = dict(files)
        return root

    def add_commit(self, tree, parents):
        value = {"tree": {"sha": tree}, "parents": [{"sha": p} for p in parents]}
        sha = oid("commit", value)
        self.commits[sha] = dict(value, sha=sha)
        return sha

    def commit_external(self, path, content):
        files = dict(self.flat_trees[self.commits[self.head]["tree"]["sha"]])
        files[path] = self.add_blob(content)
        self.head = self.add_commit(self.build_tree(files), [self.head])

    def current_files(self):
        files = self.flat_trees[self.commits[self.head]["tree"]["sha"]]
        return {p: self.blobs[s] for p, s in files.items()}

    def ref(self):
        return {"ref": "refs/heads/main", "object": {"type": "commit", "sha": self.head}}

    def request(self, method, url, **kw):
        assert kw["allow_redirects"] is False
        assert kw["headers"]["Authorization"] == "Bearer fixture"
        assert url.startswith(private.BASE)
        suffix = url[len(private.BASE):]
        self.calls.append((method, suffix))
        if method in ("POST", "PATCH"):
            assert not self.fail_if_write
            assert self.calls[-2] == ("GET", "")  # Privacy immediately before mutation.
            assert self.last_metadata_private
        if suffix == "":
            self.last_metadata_private = self.private and self.next_metadata_private
            return Reply(200, {"full_name": self.full_name, "private": self.last_metadata_private,
                               "visibility": self.visibility, "default_branch": self.branch})
        if method == "GET" and suffix == "/contents/" + private.MARKER:
            if self.marker is None:
                return Reply(404)
            return Reply(200, {"path": private.MARKER, "type": "file", "encoding": "base64",
                               "size": len(self.marker), "sha": private._git_blob_sha(self.marker),
                               "content": base64.b64encode(self.marker).decode()})
        if suffix == self.deny_suffix:
            return Reply(403, {"error": "fixture sensitive payload"})
        if method == "GET" and suffix == "/git/ref/heads/main":
            self.counts["ref"] = self.counts.get("ref", 0) + 1
            if self.conflict_before_patch and self.counts["ref"] == 2:
                self.commit_external("concurrent.json", b"{}")
            return Reply(200, self.ref())
        if method == "GET" and suffix.startswith("/git/commits/"):
            sha = suffix.rsplit("/", 1)[1]
            return Reply(200, self.commits[sha])
        if method == "GET" and suffix.startswith("/git/trees/"):
            sha = suffix.rsplit("/", 1)[1]
            return Reply(200, {"sha": sha, "tree": self.trees[sha], "truncated": self.truncated})
        if method == "GET" and suffix.startswith("/git/blobs/"):
            sha = suffix.rsplit("/", 1)[1]
            data = self.blobs[sha]
            if self.bad_blob:
                data += b"x"
            return Reply(200, {"sha": sha, "size": len(data), "encoding": "base64",
                               "content": base64.b64encode(data).decode()})
        if method == "POST" and suffix == "/git/blobs":
            assert kw["json"]["encoding"] == "base64"
            raw = base64.b64decode(kw["json"]["content"], validate=True)
            if self.deny_write_privacy_suffix == suffix:
                self.next_metadata_private = False
            return Reply(201, {"sha": self.add_blob(raw)})
        if method == "POST" and suffix == "/git/trees":
            body = kw["json"]
            files = dict(self.flat_trees[body["base_tree"]])
            for row in body["tree"]:
                assert row["mode"] == "100644" and row["type"] == "blob"
                path = row["path"]
                if "content" in row:
                    files[path] = self.add_blob(row["content"].encode())
                else:
                    files[path] = row["sha"]
            if self.deny_write_privacy_suffix == suffix:
                self.next_metadata_private = False
            return Reply(201, {"sha": self.build_tree(files)})
        if method == "POST" and suffix == "/git/commits":
            body = kw["json"]
            sha = self.add_commit(body["tree"], body["parents"])
            if self.deny_write_privacy_suffix == suffix:
                self.next_metadata_private = False
            return Reply(201, self.commits[sha])
        if method == "PATCH" and suffix == "/git/refs/heads/main":
            self.patch_count += 1
            body = kw["json"]
            assert body["force"] is False
            if self.conflict_at_patch:
                self.commit_external("concurrent.json", b"{}")
            if self.patch_status != 200:
                return Reply(self.patch_status)
            if self.commits[body["sha"]]["parents"] != [{"sha": self.head}]:
                return Reply(422)
            self.head = body["sha"]
            if self.patch_timeout:
                raise requests.ConnectionError("fixture secret detail")
            return Reply(200, self.ref())
        raise AssertionError("Unexpected API endpoint")


@pytest.fixture(autouse=True)
def actions(monkeypatch):
    for key, val in {
        "GITHUB_ACTIONS": "true", "GITHUB_EVENT_NAME": "workflow_dispatch",
        "GITHUB_REF": "refs/heads/main", "GITHUB_REPOSITORY": "Raktechx/Raking-Trading-Dashboard",
        "GITHUB_RUN_ID": "123", "GITHUB_RUN_ATTEMPT": "1",
    }.items():
        monkeypatch.setenv(key, val)
    monkeypatch.setattr(private.time, "sleep", lambda _: None)


ROOT = "backtest-data/v2/stocks_daily/"
CURSOR = ROOT + "cursor.json"
MANIFEST = ROOT + "batches/0001.json"
SHARD = ROOT + "batches/0001.csv.gz"


def batch_files(cursor=None):
    raw, meta = batch.shard_bytes([{"timestamp": "2022-01-02T00:00:00+05:30", "close": 1},
                                   {"timestamp": "2022-01-03T00:00:00+05:30", "close": 2}],
                                  ["timestamp", "close"])
    return {CURSOR: batch.json_bytes({"done": 2} if cursor is None else cursor),
            MANIFEST: batch.json_bytes(meta), SHARD: raw}


def store(api):
    return batch.BatchStore("fixture", session=api)


def test_atomic_batch_uses_one_ref_and_preserves_unrelated_files():
    api = GitAPI()
    original = api.head
    files = batch_files()
    result = store(api).commit_batch(files, cursor_path=CURSOR, expected_cursor=None)
    assert result["commit_sha"] == api.head
    assert api.commits[api.head]["parents"] == [{"sha": original}]
    assert api.current_files() == {"unrelated.txt": b"keep", **files}
    assert api.patch_count == 1
    assert [suffix for method, suffix in api.calls if method == "POST"] == [
        "/git/blobs", "/git/trees", "/git/commits"
    ]
    for p, data in files.items():
        assert result["files"][p] == {
            "blob_sha": private._git_blob_sha(data), "bytes": len(data),
            "sha256": hashlib.sha256(data).hexdigest(),
        }


def test_repeat_identical_batch_no_write_and_stale_cursor_rejected():
    api = GitAPI()
    writer = store(api)
    files = batch_files()
    writer.commit_batch(files, cursor_path=CURSOR, expected_cursor=None)
    with pytest.raises(private.StoreError, match="checkpoint changed"):
        writer.commit_batch(files, cursor_path=CURSOR, expected_cursor=None)
    assert api.patch_count == 1
    api.fail_if_write = True
    result = writer.commit_batch(files, cursor_path=CURSOR, expected_cursor={"done": 2})
    assert result["commit_sha"] == api.head


def test_single_mutable_cursor_and_immutable_conflict_no_write():
    api = GitAPI()
    writer = store(api)
    files = batch_files()
    writer.commit_batch(files, cursor_path=CURSOR, expected_cursor=None)
    before = api.head
    bad = {**files, MANIFEST: batch.json_bytes({"bad": 1}), CURSOR: batch.json_bytes({"done": 3})}
    api.fail_if_write = True
    with pytest.raises(private.StoreError, match="immutable"):
        writer.commit_batch(bad, cursor_path=CURSOR, expected_cursor={"done": 2})
    assert api.head == before
    api.fail_if_write = False
    writer.commit_batch({CURSOR: batch.json_bytes({"done": 3})},
                        cursor_path=CURSOR, expected_cursor={"done": 2})
    assert json.loads(api.current_files()[CURSOR]) == {"done": 3}
    assert api.current_files()[SHARD] == files[SHARD]


def test_exact_expected_cursor_distinguishes_bool_and_int():
    api = GitAPI()
    writer = store(api)
    writer.commit_batch({CURSOR: batch.json_bytes({"done": True})},
                        cursor_path=CURSOR, expected_cursor=None)
    api.fail_if_write = True
    with pytest.raises(private.StoreError, match="checkpoint changed"):
        writer.commit_batch({CURSOR: batch.json_bytes({"done": 2})},
                            cursor_path=CURSOR, expected_cursor={"done": 1})


@pytest.mark.parametrize("attribute,value", [
    ("private", False), ("visibility", "public"), ("full_name", "Other/Repo"),
    ("marker", None), ("marker", b"unrelated"), ("marker", b"# Raking backtest private-storage check\nSchema: 1\nRun: 124\nAttempt: 1\n"),
])
def test_wrong_repository_or_marker_stops_before_git_mutation(attribute, value):
    api = GitAPI()
    api.fail_if_write = True
    setattr(api, attribute, value)
    with pytest.raises(private.StoreError):
        store(api).commit_batch(batch_files(), cursor_path=CURSOR, expected_cursor=None)
    assert all(method == "GET" for method, _ in api.calls)


@pytest.mark.parametrize("suffix", ["/git/blobs", "/git/trees", "/git/commits"])
def test_privacy_loss_prevents_next_write_or_read(suffix):
    api = GitAPI()
    api.deny_write_privacy_suffix = suffix
    before = api.head
    with pytest.raises(private.StoreError, match="verification failed"):
        store(api).commit_batch(batch_files(), cursor_path=CURSOR, expected_cursor=None)
    assert api.head == before and api.patch_count == 0


@pytest.mark.parametrize("attribute", ["conflict_before_patch", "conflict_at_patch"])
def test_concurrent_reference_update_cannot_publish_partial_batch(attribute):
    api = GitAPI()
    setattr(api, attribute, True)
    with pytest.raises(private.StoreError, match="changed|HTTP 422"):
        store(api).commit_batch(batch_files(), cursor_path=CURSOR, expected_cursor=None)
    assert set(api.current_files()) == {"unrelated.txt", "concurrent.json"}


def test_ambiguous_patch_failure_stops_then_resumes_from_manifest():
    api = GitAPI()
    api.patch_timeout = True
    writer = store(api)
    files = batch_files()
    with pytest.raises(private.StoreError) as err:
        writer.commit_batch(files, cursor_path=CURSOR, expected_cursor=None)
    assert "fixture" not in str(err.value)
    assert api.patch_count == 1
    assert api.current_files() == {"unrelated.txt": b"keep", **files}
    api.patch_timeout = False
    api.fail_if_write = True
    writer.commit_batch(files, cursor_path=CURSOR, expected_cursor={"done": 2})
    assert api.patch_count == 1


@pytest.mark.parametrize("status", [301, 302, 403, 429, 500])
def test_patch_failure_never_retried(status):
    api = GitAPI()
    api.patch_status = status
    before = api.head
    with pytest.raises(private.StoreError, match="HTTP"):
        store(api).commit_batch(batch_files(), cursor_path=CURSOR, expected_cursor=None)
    assert api.head == before and api.patch_count == 1


@pytest.mark.parametrize("attribute", ["bad_blob", "truncated"])
def test_corrupt_or_incomplete_tree_aborts_before_ref(attribute):
    api = GitAPI()
    setattr(api, attribute, True)
    before = api.head
    with pytest.raises(private.StoreError):
        store(api).commit_batch(batch_files(), cursor_path=CURSOR, expected_cursor=None)
    assert api.head == before and api.patch_count == 0


@pytest.mark.parametrize("path", ["README.md", "backtest-data/other/data.json", ROOT+"../outside.json",
                                 ROOT+".git/config.json", ROOT+"bad.txt", ROOT+"%2e%2e/file.json"])
def test_path_safety_and_segment_scope(path):
    api = GitAPI()
    api.fail_if_write = True
    with pytest.raises(private.StoreError):
        store(api).commit_batch({CURSOR: b"{}", path: b"{}"}, cursor_path=CURSOR,
                                expected_cursor=None)
    assert not api.calls


def test_malformed_json_or_gzip_rejected_before_api():
    api = GitAPI()
    for files in ({CURSOR: b"[]"}, {CURSOR: b'{"a":NaN}'}, {CURSOR: b'{"a":1,"a":2}'},
                  {CURSOR: '{}'.encode('utf-16')}, {CURSOR: b"{}", SHARD: b"bad"}):
        with pytest.raises(private.StoreError):
            store(api).commit_batch(files, cursor_path=CURSOR, expected_cursor=None)
    assert not api.calls


def test_size_limits_before_mutation(monkeypatch):
    api = GitAPI()
    monkeypatch.setattr(batch, "MAX_CONTENT", 3)
    with pytest.raises(private.StoreError, match="invalid private batch file"):
        store(api).commit_batch({CURSOR: b'{"a":1}'}, cursor_path=CURSOR, expected_cursor=None)
    assert not api.calls


def test_shard_bytes_deterministic_and_date_metadata():
    raw1, metadata1 = batch.shard_bytes([{"timestamp": "2020-01-01", "close": 1}],
                                         ["timestamp", "close"])
    raw2, metadata2 = batch.shard_bytes([{"timestamp": "2020-01-01", "close": 1}],
                                         ["timestamp", "close"])
    assert (raw1, metadata1) == (raw2, metadata2)
    assert metadata1["rows"] == 1 and metadata1["first_date"] == "2020-01-01"
