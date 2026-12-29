"""Offline tests for the #176 private-only writer. No network or real token."""
from __future__ import annotations

import base64
import hashlib

import pytest
import requests

from raking import backtest_private_store as storage


class Reply:
    def __init__(self, status_code, data=None, headers=None):
        self.status_code = status_code
        self._data = data
        self.headers = headers or {}

    def json(self):
        return self._data


def blob_sha(raw):
    return hashlib.sha1(b"blob " + str(len(raw)).encode() + b"\x00" + raw).hexdigest()


class MemoryAPI:
    def __init__(self):
        self.files = {}
        self.calls = []
        self.private = True
        self.visibility = "private"
        self.full_name = storage.REPO
        self.branch = storage.BRANCH
        self.write_status = 200
        self.read_status = None
        self.corrupt = False
        self.privacy_loss_on_put = False
        self.metadata_calls = 0

    def request(self, method, url, **kw):
        assert kw["allow_redirects"] is False
        assert kw["headers"]["Authorization"] == "Bearer fixture"
        self.calls.append((method, url))
        assert url.startswith(storage.BASE)
        if url == storage.BASE:
            self.metadata_calls += 1
            private = self.private
            if self.privacy_loss_on_put and self.metadata_calls >= 2:
                private = False
            return Reply(200, {"full_name": self.full_name, "private": private,
                               "visibility": self.visibility, "default_branch": self.branch})
        path = url.removeprefix(storage.BASE + "/contents/")
        if method == "GET":
            assert kw["params"] == {"ref": "main"}
            if self.read_status is not None:
                return Reply(self.read_status)
            if path not in self.files:
                return Reply(404)
            data = self.files[path]
            return Reply(200, {"path": path, "type": "file", "encoding": "base64",
                               "size": len(data), "sha": "0" * 40 if self.corrupt else blob_sha(data),
                               "content": base64.b64encode(data).decode("ascii")})
        assert method == "PUT"
        body = kw["json"]
        assert body["branch"] == "main"
        if self.write_status != 200:
            return Reply(self.write_status, {"message": "mock sensitive provider detail"})
        if path in self.files:
            assert body["sha"] == blob_sha(self.files[path])
        else:
            assert "sha" not in body
        self.files[path] = base64.b64decode(body["content"], validate=True)
        return Reply(200, {"content": {}})


@pytest.fixture(autouse=True)
def actions(monkeypatch):
    monkeypatch.setenv("GITHUB_ACTIONS", "true")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "workflow_dispatch")
    monkeypatch.setenv("GITHUB_REF", "refs/heads/main")
    monkeypatch.setenv("GITHUB_REPOSITORY", "Raktechx/Raking-Trading-Dashboard")
    monkeypatch.setenv("GITHUB_RUN_ID", "123")
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "1")
    monkeypatch.setattr(storage.time, "sleep", lambda _: None)


def store(api):
    return storage.PrivateStore("fixture", session=api)


def test_constructor_refuses_missing_token_or_non_manual(monkeypatch):
    with pytest.raises(storage.StoreError, match="credential unavailable"):
        storage.PrivateStore(None)
    with pytest.raises(storage.StoreError, match="invalid private data branch"):
        storage.PrivateStore("fixture", branch="other")
    monkeypatch.setenv("GITHUB_EVENT_NAME", "pull_request")
    with pytest.raises(storage.StoreError, match="manual"):
        store(MemoryAPI())


@pytest.mark.parametrize("attribute,value", [
    ("private", False), ("visibility", "public"), ("full_name", "Raktechx/Other"),
    ("branch", "another"),
])
def test_private_identity_fails_before_write(attribute, value):
    api = MemoryAPI()
    setattr(api, attribute, value)
    with pytest.raises(storage.StoreError, match="verification failed"):
        store(api).safe_check()
    assert not api.files
    assert api.calls == [("GET", storage.BASE)]


def test_safe_check_rechecks_privacy_immediately_before_write():
    api = MemoryAPI()
    api.privacy_loss_on_put = True
    with pytest.raises(storage.StoreError, match="verification failed"):
        store(api).safe_check()
    assert all(method == "GET" for method, _ in api.calls)
    assert not api.files


def test_safe_check_only_marker_and_rechecks_write_access(monkeypatch):
    api = MemoryAPI()
    writer = store(api)
    writer.safe_check()
    assert set(api.files) == {storage.MARKER}
    assert storage.MARKER_RE.fullmatch(api.files[storage.MARKER])
    writer.safe_check()
    assert sum(method == "PUT" for method, _ in api.calls) == 2
    api.write_status = 403
    with pytest.raises(storage.StoreError, match="HTTP 403") as err:
        writer.safe_check()
    assert "sensitive" not in str(err.value)
    assert "fixture" not in str(err.value)
    with pytest.raises(storage.StoreError, match="safe check required"):
        writer.write_json("backtest-data/test.json", {"test": True})
    api.write_status = 200
    monkeypatch.setenv("GITHUB_RUN_ATTEMPT", "2")
    writer.safe_check()
    assert api.files[storage.MARKER].endswith(b"Attempt: 2\n")


def test_unsafe_existing_marker_cannot_be_overwritten():
    api = MemoryAPI()
    api.files[storage.MARKER] = b"owner's unrelated README"
    with pytest.raises(storage.StoreError, match="unrelated marker"):
        store(api).safe_check()
    assert api.files[storage.MARKER] == b"owner's unrelated README"
    assert all(method == "GET" for method, _ in api.calls)


def test_missing_invalid_marker_denies_capture_access():
    api = MemoryAPI()
    writer = store(api)
    with pytest.raises(storage.StoreError, match="safe check required"):
        writer.require_marker()
    with pytest.raises(storage.StoreError, match="safe check required"):
        writer.read_json("backtest-data/segment.json")
    api.files[storage.MARKER] = b"not the marker"
    with pytest.raises(storage.StoreError, match="safe check required"):
        writer.require_marker()
    assert all(method == "GET" for method, _ in api.calls)


def test_existing_valid_marker_then_resumable_immutable_shard_and_manifest():
    api = MemoryAPI()
    store(api).safe_check()
    writer = store(api)
    writer.require_marker()
    shard = "backtest-data/index-spot/001.csv.gz"
    rows = [{"ts": "2022-02-03T09:15:00+05:30", "close": "1"},
            {"ts": "2022-01-01T09:15:00+05:30", "close": "2"}]
    meta = writer.write_shard(shard, rows, ("ts", "close"))
    assert meta == {"sha256": hashlib.sha256(api.files[shard]).hexdigest(),
                    "rows": 2, "first_date": "2022-01-01",
                    "last_date": "2022-02-03", "bytes": len(api.files[shard])}
    assert writer.verify_shard(shard, meta)
    assert not writer.verify_shard(shard, {**meta, "rows": 3})
    assert writer.verify_shard(shard, meta["sha256"])
    assert not writer.verify_shard(shard, "0" * 64)
    assert not writer.verify_shard("backtest-data/nope.csv.gz", meta)
    writes = sum(method == "PUT" for method, _ in api.calls)
    assert writer.write_shard(shard, rows, ("ts", "close")) == meta
    assert sum(method == "PUT" for method, _ in api.calls) == writes
    with pytest.raises(storage.StoreError, match="immutable private shard differs"):
        writer.write_shard(shard, [rows[0]], ("ts", "close"))
    manifest = "backtest-data/index-spot/manifest.json"
    writer.write_json(manifest, meta, immutable=True)
    assert writer.read_json(manifest) == meta
    writer.write_json(manifest, meta, immutable=True)
    with pytest.raises(storage.StoreError, match="immutable private manifest"):
        writer.write_json(manifest, {}, immutable=True)
    writer.write_json(manifest, {"updated": True})
    assert writer.read_json(manifest) == {"updated": True}


@pytest.mark.parametrize("path", ["../data.csv.gz", "/tmp/x.json", "backtest-data/../x.json",
                                  "backtest-data/nested/%2E%2E/x.json", "backtest-data/.git/foo.json",
                                  "README.md", "https://bad.invalid/x.json"])
def test_reject_paths(path):
    api = MemoryAPI()
    writer = store(api)
    writer.safe_check()
    # .git is forbidden as a segment, not merely a dot-segment.
    with pytest.raises(storage.StoreError, match="invalid"):
        writer.read_bytes(path)


def test_private_loss_after_marker_denies_read_and_write():
    api = MemoryAPI()
    writer = store(api)
    writer.safe_check()
    api.private = False
    count = len(api.calls)
    with pytest.raises(storage.StoreError, match="verification failed"):
        writer.read_json("backtest-data/a.json")
    with pytest.raises(storage.StoreError):
        writer.write_json("backtest-data/a.json", {"a": 1})
    assert api.calls[count:] == [("GET", storage.BASE)]
    assert set(api.files) == {storage.MARKER}


@pytest.mark.parametrize("status", [301, 302, 403, 429, 500])
def test_non_missing_read_errors_denied_and_no_redirect(status):
    api = MemoryAPI()
    writer = store(api)
    writer.safe_check()
    api.read_status = status
    with pytest.raises(storage.StoreError, match="HTTP"):
        writer.read_json("backtest-data/absent.json")


def test_corrupt_git_blob_and_malformed_shard_rejected():
    api = MemoryAPI()
    writer = store(api)
    writer.safe_check()
    api.files["backtest-data/bad.csv.gz"] = b"not gzip"
    with pytest.raises(storage.StoreError, match="malformed shard"):
        writer.verify_shard("backtest-data/bad.csv.gz", "0" * 64)
    api.corrupt = True
    with pytest.raises(storage.StoreError, match="integrity mismatch"):
        writer.read_bytes("backtest-data/bad.csv.gz")


def test_network_error_is_sanitized():
    api = MemoryAPI()
    writer = store(api)
    writer.safe_check()

    def fail(*_, **__):
        raise requests.ConnectionError("secret fixture failure")

    api.request = fail
    with pytest.raises(storage.StoreError) as err:
        writer.read_json("backtest-data/absent.json")
    assert "secret" not in str(err.value)
    assert "fixture" not in str(err.value)


def test_prior_marker_not_current_dispatch_proof(monkeypatch):
    api = MemoryAPI()
    store(api).safe_check()
    monkeypatch.setenv("GITHUB_RUN_ID", "124")
    writer = store(api)
    with pytest.raises(storage.StoreError, match="current workflow safe check"):
        writer.require_marker(same_run=True)
    writer.require_marker()
    writer.safe_check()
    downloader = store(api)
    downloader.require_marker(same_run=True)
    downloader.write_json("backtest-data/current.json", {})


@pytest.mark.parametrize("key,value", [("GITHUB_REF", "refs/heads/other"), ("GITHUB_REPOSITORY", "Raktechx/Other")])
def test_unreviewed_branch_or_other_repo_denied(monkeypatch, key, value):
    monkeypatch.setenv(key, value)
    with pytest.raises(storage.StoreError, match="manual"):
        store(MemoryAPI())


@pytest.mark.parametrize("token,expected", [
    (None, "secret missing or empty"),
    ("", "secret missing or empty"),
    ("   ", "secret missing or empty"),
    (" sensitive-fixture\n", "secret has surrounding whitespace"),
])
def test_check_token_diagnosis_is_safe(monkeypatch, capsys, token, expected):
    from raking import backtest_download as download
    if token is None:
        monkeypatch.delenv("DATA_REPO_TOKEN", raising=False)
    else:
        monkeypatch.setenv("DATA_REPO_TOKEN", token)
    assert download.main(["check"]) == 1
    assert capsys.readouterr().out == f"FAIL: {expected}\n"


@pytest.mark.parametrize("attribute,value,expected", [
    ("private", False, "repository not private"),
    ("visibility", "untrusted-fixture", "repository not private"),
    ("full_name", "untrusted-fixture", "repository identity mismatch"),
    ("branch", "untrusted-fixture", "default branch not main"),
    ("write_status", 403, "marker write failed (HTTP 403)"),
    ("write_status", 422, "marker write failed (HTTP 422)"),
    ("read_status", 401, "marker read failed (HTTP 401)"),
])
def test_check_diagnosis_for_private_metadata_and_marker(monkeypatch, capsys, attribute, value, expected):
    from raking import backtest_download as download
    api = MemoryAPI()
    setattr(api, attribute, value)
    monkeypatch.setattr(download, "PrivateStore", lambda _: store(api))
    assert download.main(["check"]) == 1
    assert capsys.readouterr().out == f"FAIL: {expected}\n"
    assert not api.files


@pytest.mark.parametrize("status", [401, 403, 404, 502])
def test_check_metadata_http_diagnosis(monkeypatch, capsys, status):
    from raking import backtest_download as download

    class Denied(MemoryAPI):
        def request(self, method, url, **kwargs):
            assert method == "GET" and url == storage.BASE
            return Reply(status, {"message": "sensitive-response"})

    monkeypatch.setattr(download, "PrivateStore", lambda _: store(Denied()))
    assert download.main(["check"]) == 1
    assert capsys.readouterr().out == f"FAIL: GitHub repository metadata failed (HTTP {status})\n"


def test_check_unknown_exception_and_untrusted_category_never_leak(monkeypatch, capsys):
    from raking import backtest_download as download
    for failure in [storage.StoreError("sensitive-fixture", code="arbitrary-secret"),
                    storage.StoreError("sensitive-fixture", code="marker_write", http_status="arbitrary-secret"),
                    RuntimeError("sensitive-fixture")]:
        def denied(_):
            raise failure
        monkeypatch.setattr(download, "PrivateStore", denied)
        assert download.main(["check"]) == 1
        assert capsys.readouterr().out in {
            "FAIL: private storage verification failed\n", "FAIL: marker write request failed\n", "FAIL\n"}


@pytest.mark.parametrize("failure,expected", [
    (storage.StoreError("sensitive response", code="storage_write", http_status=403),
     "private storage write failed (HTTP 403)"),
    (storage.StoreError("sensitive response", code="storage_rate_limit", http_status=429),
     "private storage rate limit failed (HTTP 429)"),
    (storage.StoreError("sensitive response", code="storage_read", http_status=502),
     "private storage read failed (HTTP 502)"),
    (storage.StoreError("immutable private shard differs"), "immutable shard differs"),
    (storage.StoreError("private write readback failed"), "private checkpoint write readback failed"),
    (storage.StoreError("sensitive response", code="untrusted-path"),
     "private storage verification failed"),
    (storage.StoreError("sensitive response", code="storage_write", http_status="secret"),
     "private storage write request failed"),
])
def test_download_storage_diagnosis_is_allowlisted(monkeypatch, capsys, failure, expected):
    from raking import backtest_download as download

    def denied(_):
        raise failure
    from raking import backtest_batch_store
    monkeypatch.setattr(backtest_batch_store, "BatchStore", denied)
    assert download.main(["stocks_daily"]) == 1
    assert capsys.readouterr().out == f"FAIL: {expected}\n"


@pytest.mark.parametrize("message,expected", [
    ("unordered or duplicate candles", "unordered or duplicate candle timestamps"),
    ("private shard verification failed", "private shard integrity failed"),
    ("sensitive provider path", "private checkpoint verification failed"),
])
def test_download_checkpoint_diagnosis_is_allowlisted(monkeypatch, capsys, message, expected):
    from raking import backtest_download as download

    def denied(_):
        raise download.DownloadError(message)
    from raking import backtest_batch_store
    monkeypatch.setattr(backtest_batch_store, "BatchStore", denied)
    assert download.main(["stocks_daily"]) == 1
    assert capsys.readouterr().out == f"FAIL: {expected}\n"


@pytest.mark.parametrize("status,headers,expected", [
    (403, {}, "private storage write failed (HTTP 403)"),
    (403, {"Retry-After": "60"}, "private storage rate limit failed (HTTP 403)"),
    (429, {}, "private storage rate limit failed (HTTP 429)"),
    (502, {}, "private storage write failed (HTTP 502)"),
])
def test_real_private_request_diagnosis_preserves_checkpoint(status, headers, expected):
    class DeniedWrite(MemoryAPI):
        fail = False

        def request(self, method, url, **kw):
            if self.fail and method == "PUT":
                return Reply(status, {"message": "mock-sensitive"}, headers)
            return super().request(method, url, **kw)

    api = DeniedWrite()
    writer = store(api)
    writer.safe_check()
    writer.write_json("backtest-data/state.json", {"tasks": 78})
    checkpoint = api.files["backtest-data/state.json"]
    api.fail = True
    with pytest.raises(storage.StoreError) as error:
        writer.write_json("backtest-data/state.json", {"tasks": 79})
    assert storage.check_diagnostic(error.value) == expected
    assert api.files["backtest-data/state.json"] == checkpoint


@pytest.mark.parametrize("status,headers", [
    (403, {"X-RateLimit-Remaining": "0", "X-RateLimit-Reset": "1234567890"}),
    (403, {"Retry-After": "60"}),
    (429, {}),
])
def test_metadata_rate_limit_true_stops_without_retry_or_header_leak(status, headers):
    class Limited(MemoryAPI):
        def request(self, method, url, **kw):
            self.calls.append((method, url))
            return Reply(status, {"message": "sensitive-body"}, headers)

    api = Limited()
    writer = store(api)
    with pytest.raises(storage.StoreError) as error:
        writer.safe_check()
    assert storage.check_diagnostic(error.value) == f"private storage rate limit failed (HTTP {status})"
    assert api.calls == [("GET", storage.BASE)]
    with pytest.raises(storage.StoreError):
        writer.check_private()
    assert api.calls == [("GET", storage.BASE)]
    assert not api.files
    assert "sensitive-body" not in str(error.value)


def test_budget_zero_on_success_prohibits_next_request():
    class LastCall(MemoryAPI):
        def request(self, method, url, **kw):
            response = super().request(method, url, **kw)
            response.headers = {"X-RateLimit-Remaining": "0", "X-RateLimit-Resource": "core"}
            return response

    api = LastCall()
    writer = store(api)
    with pytest.raises(storage.StoreError) as error:
        writer.safe_check()
    assert storage.check_diagnostic(error.value) == "private storage rate limit request failed"
    assert api.calls == [("GET", storage.BASE)]
    assert not api.files


def test_core_budget_is_conservative_and_ignores_invalid_header():
    writer = store(MemoryAPI())
    for count, resource in [("123", "core"), ("secrets-not-a-count", "core"), ("0", "search"), ("5000", "core")]:
        writer._observe_api_budget(Reply(200, {}, {"X-RateLimit-Remaining": count,
                                                  "X-RateLimit-Resource": resource}))
    writer.require_api_budget(123)
    with pytest.raises(storage.StoreError) as error:
        writer.require_api_budget(124)
    assert storage.check_diagnostic(error.value) == "private storage API budget low; retry after cooldown"


PLAN = "backtest-data/v1/index_options/plans/00002-123-1-123456/00000.json"
CURSOR = "backtest-data/v1/index_options/manifest.json"
PAGE = {"tasks": [{"segment": "index_options"}]}


class DelayedPlanAPI(MemoryAPI):
    """Contents response acknowledges bytes before branch GET sees the file."""

    def __init__(self, path=PLAN, reads=(404, 200), ack="exact"):
        super().__init__()
        self.path = path
        self.reads = list(reads)
        self.ack = ack
        self.written = False

    def request(self, method, url, **kw):
        target = url == storage.BASE + "/contents/" + self.path
        if target and method == "GET" and self.written and self.reads:
            status = self.reads.pop(0)
            if status != 200:
                self.calls.append((method, url))
                if status == "unequal":
                    raw = b"different"
                    return Reply(200, {"path": self.path, "type": "file", "encoding": "base64",
                                       "size": len(raw), "sha": blob_sha(raw),
                                       "content": base64.b64encode(raw).decode("ascii")})
                if status == "bad_hash":
                    self.corrupt = True
                    self.calls.pop()
                    return super().request(method, url, **kw)
                headers = {"X-RateLimit-Remaining": "1"} if status == "budget" else {}
                return Reply(404 if status == "budget" else status, headers=headers)
        result = super().request(method, url, **kw)
        if target and method == "PUT" and result.status_code == 200:
            self.written = True
            content = {"path": self.path, "sha": blob_sha(self.files[self.path])}
            if self.ack == "missing":
                content = {}
            elif self.ack == "wrong_sha":
                content["sha"] = "0" * 40
            elif self.ack == "wrong_path":
                content["path"] = CURSOR
            result = Reply(201, {"content": content})
        return result


def _delayed_writer(api):
    writer = store(api)
    writer.safe_check()
    api.files[CURSOR] = b'{"generation":null,"tasks":38244}\n'
    return writer, api.files[CURSOR]


def _target_calls(api):
    return [method for method, url in api.calls
            if url == storage.BASE + "/contents/" + api.path]


def test_new_immutable_index_plan_page_reconciles_one_missing_read(monkeypatch):
    api = DelayedPlanAPI()
    writer, cursor = _delayed_writer(api)
    sleeps = []
    monkeypatch.setattr(storage.time, "sleep", sleeps.append)
    writer.write_json(PLAN, PAGE, immutable=True)
    assert _target_calls(api) == ["GET", "PUT", "GET", "GET"]
    assert sleeps == [storage.PLAN_READBACK_DELAY_SECONDS]
    assert api.files[CURSOR] == cursor
    assert writer.read_json(PLAN) == PAGE


@pytest.mark.parametrize("reads,ack,expected_calls", [
    ((404, 404), "exact", ["GET", "PUT", "GET", "GET"]),
    ((404, "unequal"), "exact", ["GET", "PUT", "GET", "GET"]),
    ((404, "bad_hash"), "exact", ["GET", "PUT", "GET", "GET"]),
    ((404, 401), "exact", ["GET", "PUT", "GET", "GET"]),
    ((404, 403), "exact", ["GET", "PUT", "GET", "GET"]),
    ((404, 429), "exact", ["GET", "PUT", "GET", "GET"]),
    ((404, 200), "missing", ["GET", "PUT", "GET"]),
    ((404, 200), "wrong_sha", ["GET", "PUT", "GET"]),
    ((404, 200), "wrong_path", ["GET", "PUT", "GET"]),
    (("unequal", 200), "exact", ["GET", "PUT", "GET"]),
    (("bad_hash", 200), "exact", ["GET", "PUT", "GET"]),
    ((401, 200), "exact", ["GET", "PUT", "GET"]),
    ((403, 200), "exact", ["GET", "PUT", "GET"]),
    ((429, 200), "exact", ["GET", "PUT", "GET"]),
    (("budget", 200), "exact", ["GET", "PUT", "GET"]),
])
def test_delayed_plan_failure_is_bounded_and_preserves_cursor(reads, ack, expected_calls):
    api = DelayedPlanAPI(reads=reads, ack=ack)
    writer, cursor = _delayed_writer(api)
    with pytest.raises(storage.StoreError):
        writer.write_json(PLAN, PAGE, immutable=True)
    assert _target_calls(api) == expected_calls
    assert api.files[CURSOR] == cursor


@pytest.mark.parametrize("path,immutable", [
    (PLAN, False),
    (PLAN.replace("-123-1-", "-124-1-"), True),
    (PLAN.replace("-123-1-", "-123-2-"), True),
    (PLAN.replace("index_options", "stock_options"), True),
    (CURSOR, False),
    ("backtest-data/v1/index_options/universe.json", True),
])
def test_other_paths_and_mutable_writes_keep_strict_readback(path, immutable):
    api = DelayedPlanAPI(path=path)
    writer, cursor = _delayed_writer(api)
    with pytest.raises(storage.StoreError, match="readback failed"):
        writer.write_json(path, PAGE, immutable=immutable)
    assert _target_calls(api) == ["GET", "PUT", "GET"]


def test_retry_rechecks_privacy_and_stops_before_second_contents_get(monkeypatch):
    api = DelayedPlanAPI()
    writer, cursor = _delayed_writer(api)
    monkeypatch.setattr(storage.time, "sleep", lambda _: setattr(api, "private", False))
    with pytest.raises(storage.StoreError, match="verification failed"):
        writer.write_json(PLAN, PAGE, immutable=True)
    assert _target_calls(api) == ["GET", "PUT", "GET"]
    assert api.files[CURSOR] == cursor


def test_marker_remains_strict_on_missing_readback():
    api = DelayedPlanAPI(path=storage.MARKER)
    writer = store(api)
    with pytest.raises(storage.StoreError, match="readback failed"):
        writer.safe_check()
    assert _target_calls(api) == ["GET", "PUT", "GET"]
    with pytest.raises(storage.StoreError, match="safe check required"):
        writer.write_json(PLAN, PAGE, immutable=True)


def test_immediate_plan_readback_has_no_extra_request_or_delay(monkeypatch):
    api = DelayedPlanAPI(reads=(200,))
    writer, _ = _delayed_writer(api)
    sleeps = []
    monkeypatch.setattr(storage.time, "sleep", sleeps.append)
    writer.write_json(PLAN, PAGE, immutable=True)
    assert _target_calls(api) == ["GET", "PUT", "GET"]
    assert sleeps == []


@pytest.mark.parametrize("last_read,activated", [(200, True), (404, False)])
def test_real_discovery_activates_only_after_every_page_verifies(monkeypatch, last_read, activated):
    from raking import backtest_download_batch as batch
    from raking import backtest_download as download

    second = PLAN.replace("00000.json", "00001.json")
    api = DelayedPlanAPI(path=second, reads=(404, last_read))
    writer, _ = _delayed_writer(api)
    state = {"segment": "index_options", "symbol_index": 2, "end": "2026-12-27",
             "generation": None, "tasks": 38244}
    before = state.copy()
    api.files[CURSOR] = storage._json_bytes(before)
    commits = []

    class Provider:
        def list_tasks(self, segment, start, end, *, universe):
            return iter([{"segment": segment, "fixture": 1},
                         {"segment": segment, "fixture": 2}])

    def activate(files, *, cursor_path, expected_cursor):
        assert cursor_path == CURSOR
        assert expected_cursor == before
        assert writer.read_json(PLAN)["tasks"][0]["fixture"] == 1
        assert writer.read_json(second)["tasks"][0]["fixture"] == 2
        commits.append(files)
        api.files.update(files)

    monkeypatch.setattr(writer, "commit_batch", activate, raising=False)
    monkeypatch.setattr(download, "PAGE", 1)
    monkeypatch.setattr(batch.time, "monotonic_ns", lambda: 123456)
    if activated:
        assert batch.discover_plan(writer, Provider(), "index_options", state, [{}, {}, {}],
                                   float("inf"))
        assert len(commits) == 1
        assert writer.read_json(CURSOR)["generation"] == "123-1-123456"
        assert state["plan_tasks"] == 2
    else:
        with pytest.raises(storage.StoreError, match="readback failed"):
            batch.discover_plan(writer, Provider(), "index_options", state, [{}, {}, {}],
                                float("inf"))
        assert commits == []
        assert state == before
        assert writer.read_json(CURSOR) == before
