# Netlint v1 · CLI and TCP runner interface

The Developer owns the request, response checks and final deployment decision. The Network Engineer owns the lab, TCP measurements, evidence files and baseline recovery.

**Example exchange** · [request.example.json](request.example.json) and [response.example.json](response.example.json) describe an S1 diagnostic. The measurement, counters and reset log are synthetic. The SHA identifies the fixture revision used for this example. Generate a fresh request for a real run.

## Try the contract offline

From `backend/`, print an S1 diagnostic request with a fresh run ID and the local Git commit, then run the protocol tests.

```bash
uv run python -m app.integrations.runner
uv run python -m pytest -q tests/unit/test_manifest.py tests/integration/test_runner.py
```

The integration tests launch a synthetic subprocess in a temporary directory. These commands do not start Docker or apply a network change. Synthetic results cannot establish lab acceptance.

## 1. Developer → Network

Use [RunnerFixture](../../../app/integrations/runner.py) on each side with an independently selected, trusted scenario directory and full Git commit ID. Resolve the fixture name from the local catalog. Never use a request field as a filesystem path or shell command.

```python
from pathlib import Path
from subprocess import check_output

from app.integrations.runner import RunnerFixture

sha = check_output(["git", "rev-parse", "HEAD"], text=True).strip()
fixture = RunnerFixture.load(Path("contracts/v1/examples/S1"), sha=sha)
request = fixture.build_manifest(mode="diagnostic", selected=["T3"])
request_json = request.model_dump_json(indent=2)
```

The [execution adapter](../../../app/integrations/execution.py) creates `backend/runs/<run_id>/request.json` in UTF-8 and appends `--manifest` and the absolute path as separate arguments. It rejects an existing run ID. The runner has 90 seconds including recovery. Reserve time to restore and verify the baseline before the deadline. A forced timeout leaves recovery unverified.

| Field | Rule |
| --- | --- |
| `version`, `run_id` | Version string `1.0` and a unique run identifier of 1–64 letters, digits, underscores or hyphens. The builder generates a random UUID by default. |
| `fixture`, `revision` | Scenario directory name and candidate revision, e.g. `S1` and `c1`. |
| `sha` | Full lowercase Git commit ID. Compare it with the local checkout before running. |
| `fixture_sha256` | One lowercase SHA-256 digest per required YAML filename. Decode UTF-8, normalize CRLF and CR to LF, then encode UTF-8 and hash. Preserve all other whitespace, including the final newline. Exclude the sample result JSON. |
| `mode`, `selected` | A nonempty list of unique test IDs. Full requires every test. Selective requires every `always: true` test. Diagnostic accepts only S1 with T3. |
| `timeout_ms` | Positive integer matching the test catalog, at most 1,500 ms per probe. |

The runner calls `fixture.parse_manifest(request_json)` before touching the lab. Reject mismatched inputs. Both sides must use the same checked-out revision for an integrated run. The SHA and hashes establish consistency with local inputs. They cannot establish that those inputs came from a trusted branch.

## 2. Network → Developer

Write exactly one UTF-8 JSON object to stdout for a completed run. Send logs to stderr. Return the verified identity fields (`version`, `run_id`, `fixture`, `revision`, `sha`, `fixture_sha256`), `results` and `reset`. Unknown fields and duplicate keys are rejected.

- Return one measured [ProbeResult](../../../app/schemas/result.py) per selected ID in any order. Its expected result must match the referenced policy. Only PASS and FAIL are completed measurements.
- Keep the probe log, elapsed milliseconds and supporting evidence. For DENY, verify listener readiness, routing and the firewall counter. A timeout alone is inconclusive. Use UNREACHABLE for confirmed candidate-caused path failures. Treat unexplained infrastructure problems as errors.
- Restore the baseline even when a probe fails. Verify recovery before reporting `reset.verified = true` and include a nonblank `reset.evidence` log reference. For S1, recheck that T3 is allowed after restoration.
- Exit 0 when all selected measurements and recovery completed, including a measured FAIL. Exit 2 for invalid input, infrastructure failure or unverified recovery. Keep failure logs even when a complete response is unavailable.

Write nonempty evidence files under the directory containing `request.json` before exiting. Use paths relative to that directory for `reset.evidence` and each probe's `evidence` string or `evidence.log` field. For an actual DENY, supply the object form from the example with `listener_ready: true`, `route_ok: true` and a positive integer `drop_delta`. The adapter checks these fields and file presence. The Network Engineer remains responsible for the measurements and reset verification recorded in those files.

## 3. Developer checks the reply

Pass a trusted executable and fixed arguments from the local lab configuration. The Network Engineer supplies the live command. The caller can use the fixture and request from section 1.

```python
from app.integrations.execution import execute_runner

def run_diagnostic(runner_argv: list[str]):
    return execute_runner(fixture, request, command=runner_argv)
```

The adapter streams raw output to `stdout.log` and `stderr.log`. It uses `fixture.parse_response` to check the process exit, identity, measurements and reset. It publishes `response.json` atomically after checking evidence. On execution or validation failure it saves `error.json` with the run ID, process return code when available and error message, then raises `RunnerError`. The adapter reserves these filenames and `request.json` for its own use. The entire local run directory is ignored by Git.

| Runner outcome | CLI responsibility |
| --- | --- |
| Completed S1 diagnostic with only T3 | Preserve separately for integration debugging. Never produce a deployment verdict from this run. |
| Completed Full or Selective run | Merge measurements with static checks, verify evidence and reset, and add SKIPPED rows for unselected probes with null actual and ms. Check the complete result against the YAML contract. |
| Missing runner, timeout, malformed output, hash mismatch or failed reset | Report ERROR (2) and block deployment, even if individual probes passed. |

Only the final CLI decides PASS (0), confirmed FAIL (1) or ERROR (2). The runner never supplies a gate or deployment marker. The [sample validation report](../examples/S1/validation-result.json) stays PENDING.
