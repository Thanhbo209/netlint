# Dev N03/N04: kiểm tra logic độc lập với VMware, đo mạng thật ghi riêng trong báo cáo.
import importlib
import json
import subprocess
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock

import pytest

from app.schemas.result import ProbeResult


@pytest.fixture
def modules(monkeypatch):
    # Dev N03: giữ lab chạy độc lập bằng Python hệ thống trong VM.
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[3] / "lab"))
    return SimpleNamespace(
        net=importlib.import_module("init_net"),
        runner=importlib.import_module("runner"),
        cli=importlib.import_module("check_s1"),
    )


@pytest.fixture
def manifest():
    return {
        "version": "1.0",
        "run_id": "n03-test",
        "fixture": "S1",
        "revision": "c1",
        "selected": ["T1", "T2", "T3", "T4", "T5", "T6"],
        "timeout_ms": 1500,
    }


def test_routes_and_policy(modules):
    # Dev N03: giữ đúng hai chiều, không đưa default route hoặc IP host vào lab.
    net = modules.net
    docs = net.fixture()
    entries = set(net.routes(docs))
    assert len(entries) == 16
    assert ("r1", "10.42.30.0/24", "10.42.1.3") in entries
    assert ("fw", "10.42.0.0/24", "10.42.1.2") in entries
    assert ("db", "10.42.20.0/24", "10.42.30.2") in entries
    assert all(cidr.startswith("10.42.") for _, cidr, _ in entries)
    baseline = net.ruleset(docs, "b1")
    assert "flush ruleset" not in baseline and "policy drop;" in baseline
    assert baseline.count("counter accept") == 3
    assert baseline.count("counter drop") == 3
    assert net.ruleset(docs, "c1") == baseline.replace(
        'accept comment "T3"', 'drop comment "T3"'
    )


@pytest.mark.parametrize(
    "change",
    [
        {"version": "1.1"},
        {"fixture": "../S1"},
        {"revision": "c2"},
        {"run_id": "../x"},
        {"timeout_ms": 2000},
        {"timeout_ms": 1500.0},
        {"selected": []},
        {"selected": ["T1", "T1"]},
        {"selected": ["T7"]},
        {"selected": "T3"},
        {"sha256": "wrong"},
        {"ip": "localhost"},
    ],
)
def test_bad_manifest_never_opens_lab(modules, manifest, change, monkeypatch, capsys):
    # Dev N04: từ chối ngay trước mọi lệnh Docker.
    start = Mock()
    monkeypatch.setattr(modules.runner, "open_lab", start)
    assert modules.runner.main([json.dumps(manifest | change)]) == 2
    start.assert_not_called()
    assert json.loads(capsys.readouterr().out)["code"] == "BAD_MANIFEST"


def test_duplicate_keys(modules, manifest):
    with pytest.raises(ValueError, match="Duplicate"):
        modules.runner.parse_manifest(
            '{"version":"1.0",' + json.dumps(manifest)[1:], modules.net.fixture()
        )


def test_missing_runner(modules, monkeypatch, tmp_path, capsys):
    # Dev N04: thiếu runner phải chặn, không dùng lại kết quả của lượt trước.
    monkeypatch.setattr(modules.cli, "RUNNER", tmp_path / "absent.py")
    assert modules.cli.main(["c1"]) == 2
    assert json.loads(capsys.readouterr().out)["code"] == "LAB_ERROR"


def mock_lab(modules, verdict="drop", count=2, outcome="timeout"):
    lab = Mock()
    lab.docs = modules.net.fixture()
    lab.counter.side_effect = [(1, verdict), (count, verdict)]
    lab.run.return_value = json.dumps([outcome, 1500.5, 45123])
    return lab


@pytest.mark.parametrize(("tid", "status"), [("T3", "FAIL"), ("T4", "PASS")])
def test_evidence_agrees_with_policy(modules, tid, status):
    # Dev N03: T3 và T4 có cùng kết quả mạng, kỳ vọng khác nhau.
    lab = mock_lab(modules)
    row = modules.runner.probe(lab, tid)
    assert ProbeResult.model_validate(row).status == status
    assert row["actual"] == "DENY"
    assert lab.listener.call_count == 2
    assert lab.run.call_args.args[0] == ("api" if tid == "T3" else "web")


@pytest.mark.parametrize(
    "change", [{"count": 1}, {"verdict": "accept"}, {"outcome": "connected"}]
)
def test_no_false_deny(modules, change):
    # Dev N03: timeout thiếu bằng chứng, sai luật hoặc đi tắt đều là ERROR.
    with pytest.raises(RuntimeError):
        modules.runner.probe(mock_lab(modules, **change), "T4")


def test_db_stops_during_probe(modules):
    lab = mock_lab(modules)
    lab.listener.side_effect = [None, RuntimeError("DB down")]
    with pytest.raises(RuntimeError, match="DB down"):
        modules.runner.probe(lab, "T4")


@pytest.mark.parametrize("reset_error", [False, True])
def test_restore_after_failed_measurement(modules, manifest, monkeypatch, reset_error):
    # Dev N04: lỗi giữa chừng vẫn chạy reset, lỗi reset ưu tiên hơn lỗi đo.
    lab = Mock()
    lab.docs = modules.net.fixture()
    events = []

    def fake_measure(lab, ids, stage):
        events.append(stage)
        if stage == "candidate":
            raise RuntimeError("probe error")
        return [{"status": "FAIL" if reset_error and stage == "reset" else "PASS"}]

    monkeypatch.setattr(modules.runner, "measure", fake_measure)
    with pytest.raises(
        RuntimeError, match="reset failed" if reset_error else "probe error"
    ):
        modules.runner.execute(lab, manifest)
    assert events == ["baseline", "candidate", "reset"]
    assert [c.args for c in lab.apply.call_args_list] == [("c1",), ("b1",)]


@pytest.mark.parametrize("bad", ["src", "dst", "port", "tcp", "packets_after"])
def test_cli_rejects_wrong_evidence(modules, manifest, bad):
    # Dev N03: bằng chứng của luồng khác không thể dùng để hợp thức hóa T3.
    lab = mock_lab(modules)
    row = modules.runner.probe(lab, "T3")
    manifest["selected"] = ["T3"]
    response = {**manifest, "results": [row]}
    assert modules.cli.check(response, manifest, lab.docs) == 1
    row["evidence"][bad] = "invalid"
    with pytest.raises(ValueError, match="Invalid measurement"):
        modules.cli.check(response, manifest, lab.docs)


# Dev N03: tái hiện container N02 cũ được Compose giữ lại, không có State.Health.
@pytest.mark.parametrize(
    ("node", "ip", "port"), [("web", "10.42.10.10", 80), ("api", "10.42.20.10", 8000)]
)
def test_legacy_listener_without_health(modules, monkeypatch, node, ip, port):
    verify = modules.net.verify
    command = Mock(return_value=node)
    monkeypatch.setattr(verify, "docker", command)
    verify.verify_listener(node, "cid", ip, {"Running": True})
    command.assert_called_once_with(
        "exec", "cid", "wget", "-T", "2", "-qO-", f"http://{ip}:{port}/health"
    )


@pytest.mark.parametrize(
    "health", [None, {}, {"Status": "starting"}, {"Status": "unhealthy"}]
)
def test_bad_health_is_not_legacy(modules, monkeypatch, health):
    # Dev N03: khi Docker đã có Health, không cho qua bằng đường kiểm tra dự phòng.
    verify = modules.net.verify
    command = Mock(return_value="web")
    monkeypatch.setattr(verify, "docker", command)
    with pytest.raises(ValueError, match="Docker health"):
        verify.verify_listener(
            "web", "cid", "10.42.10.10", {"Running": True, "Health": health}
        )
    command.assert_not_called()


@pytest.mark.parametrize(
    "state", [{"Running": True}, {"Running": True, "Health": {"Status": "healthy"}}]
)
def test_wrong_listener_always_fails(modules, monkeypatch, state):
    # Dev N03: kể cả khi healthy, Web trả nội dung của API vẫn là lỗi hạ tầng.
    verify = modules.net.verify
    monkeypatch.setattr(verify, "docker", Mock(return_value="api"))
    with pytest.raises(ValueError, match="expected web"):
        verify.verify_listener("web", "cid", "10.42.10.10", state)


def test_no_health_requires_live_database(modules, monkeypatch):
    # Dev N03: không nhận DB ngừng phục vụ làm bằng chứng DENY.
    verify = modules.net.verify
    command = Mock(side_effect=subprocess.CalledProcessError(2, "pg_isready"))
    monkeypatch.setattr(verify, "docker", command)
    with pytest.raises(subprocess.CalledProcessError):
        verify.verify_listener("db", "cid", "10.42.30.10", {"Running": True})
    assert "pg_isready" in command.call_args.args
