# Netlint v1 · CLI and TCP runner interface

The Developer owns the request, response checks and final deployment decision. The Network Engineer owns the lab, TCP measurements, evidence files and baseline recovery.

**Example exchange** · [request.example.json](request.example.json) and [response.example.json](response.example.json) describe an S1 diagnostic. The measurement, counters and reset log are synthetic. The SHA identifies the fixture revision used for this example. Generate a fresh request for a real run.

## Try the contract offline

From `backend/`, print an S1 diagnostic request with a fresh run ID and the local Git commit, then run the protocol tests.

```bash
uv run python -m app.integrations.runner
uv run python -m pytest -q tests/unit/test_manifest.py tests/unit/test_network_adapter.py tests/unit/test_network_recovery.py tests/integration/test_runner.py tests/integration/test_network_manifest.py tests/integration/test_cli.py
```

### Checkpoint 5 · Offline end-to-end tests

The Developer tests start the CLI and run the actual N03 entry point in a child process. The [offline lab substitute](../../../tests/integration/offline_n03.py) simulates TCP and firewall observations from the fixture and blocks external lab commands. The N03 parser, measurement logic, reset sequence and output formatting run unchanged. Test reports stay in temporary directories. Synthetic results cannot establish live lab acceptance.

By default, the tests use the checkout's `lab/runner.py`. On a Developer branch without N03, the runner-dependent cases skip unless you select a trusted local Git revision. From `backend/` in PowerShell, run the focused checks against the merged version with

```powershell
$env:NETLINT_TEST_N03_REF = "14544c6"
try {
    uv run python -m pytest -q tests/integration/test_network_manifest.py tests/integration/test_cli.py -k n03
} finally {
    Remove-Item Env:NETLINT_TEST_N03_REF
}
```

The test fixture extracts the selected revision's lab and S1 inputs into a temporary directory without switching branches. An explicit revision that lacks the runner fails the tests.

| Offline case | Expected CLI outcome |
| --- | --- |
| Baseline | PASS (0), all six probes verified |
| S1 | FAIL (1), F3 traced to T3 and downstream services, all six reset probes pass |
| T3 diagnostic | Exit 1 for T3 alone, full reset, no gate |
| Unavailable baseline listener | ERROR (2) before the candidate runs |
| Unchanged T3 counter | ERROR (2) even after successful recovery |
| Failed recovery path or T3 still blocked after reset | ERROR (2), raw logs retained, no verified response |

## N03 runner connection

Use an integrated checkout containing both the Developer adapter and `lab/runner.py`. From `backend/` on the prepared Netlint VM, choose `--runner-protocol n03` before `--runner`. The examples assume the lab operator has already configured the permissions required by the Network runner. All arguments after `--runner` belong to the child command.

```bash
uv run netlint validate --dir contracts/v1/examples/Baseline --runner-protocol n03 --runner python3 -B ../lab/runner.py
uv run netlint validate --dir contracts/v1/examples/S1 --runner-protocol n03 --runner python3 -B ../lab/runner.py
uv run netlint validate --mode diagnostic --runner-protocol n03 --runner python3 -B ../lab/runner.py
```

The CLI preserves the complete Developer manifest in `request.json`. It sends the contents of `network-request.json` as one compact JSON argument. Baseline maps to S1 revision `b1`, and the S1 candidate maps to `c1`. The runner receives the selected revision's SHA-256. The Git SHA and full fixture hashes remain local.

**Checkpoint 3 verifies inline probe evidence.** Each row must match the selected probe's policy, source and destination IPv4 addresses, and TCP destination port. The source port is assigned at runtime and must be in the range 1–65535. Both outcomes require a ready listener and an increasing firewall packet counter.

| Observed result | TCP outcome | Firewall action |
| --- | --- | --- |
| ALLOW | `connected` | `accept` |
| DENY | `timeout` | `drop` |

For example, T3 can have valid DENY evidence and still be a measured FAIL because P3 expects ALLOW. Socket scheduling can push the measured duration slightly past 1,500 ms. Elapsed time alone cannot establish DENY.

The CLI saves `network-response.json` after every stdout row passes these checks. This file preserves the fields returned by N03. The original process output remains in `stdout.log` and `stderr.log`.

### Checkpoint 4 · Verify the final baseline

The Developer adapter reads the stage records in the same process's `stderr.log`. Every baseline and reset probe must pass with valid evidence. The measurements reported on stdout must match their corresponding logged rows, including elapsed time and packet counters.

| Request | Required stage order | Final evidence |
| --- | --- | --- |
| Baseline `b1` | Six baseline probes | The baseline itself, since no candidate was applied |
| S1 `c1` | Six baseline probes, selected candidate probes, six reset probes | The reset probes, including T3 restored to ALLOW |
| S1 T3 diagnostic | Six baseline probes, candidate T3, six reset probes | The full reset, with no deployment gate |

On success, `recovery.json` records the run ID, final stage, log reference and six passing measurements. The CLI then writes a normalized `response.json`. Its fixture name, Git SHA and fixture hashes come from the local request. The adapter sets `reset.verified` after confirming the final baseline state. The `stage` in `recovery.json` distinguishes a baseline-only run from a reset after a candidate.

Missing, repeated, out-of-order, inconsistent or failed recovery measurements produce ERROR (2), even if the candidate had a confirmed violation or the runner exited 0. The raw logs and `error.json` remain available for review. An unverified run cannot publish a successful response. For verified T3 diagnostics the exit code describes T3 alone, and the CLI omits `validation-result.json`.

## Full validation acceptance criteria

1. **Baseline** uses S1's approved snapshot as both inputs. Confirm all six measurements and recovery before accepting exit 0.
2. **S1** removes F3. Confirm T3 changes from ALLOW to DENY with the database listener ready, a working route and an increased drop counter. The expected full report is FAIL with exit 1. The service path DB → API → Web shows potential impact.
3. **Recovery** must restore baseline access and recheck T3 as ALLOW. Review the reset log before continuing. An unverified reset or missing runner produces ERROR with exit 2. Run `uv run netlint validate` without a runner to exercise the missing-runner case safely.

The CLI prints the full v1 report to stdout and saves it under `runs/<run_id>/validation-result.json`. Set `--run-id` to supply a unique label. By default the CLI generates a UUID. Both `--mode full` and `--mode auto` run T1 through T6 at this milestone. The static check covers contract validation. This milestone does not authorize deployment.

For the default file-based protocol, `--mode diagnostic` runs only S1 T3. Exit 0 or 1 describes that single verified measurement, and exit 2 indicates an error. A diagnostic never writes a full report or decides the gate.

Developer review covers [the CLI](../../../app/cli.py), [impact paths](../../../app/engines/impact.py), and [the execution adapter](../../../app/integrations/execution.py). Network review covers [Baseline](../examples/Baseline), [S1](../examples/S1), the live runner and its probe and reset logs. Both sides should compare the manifest SHA and fixture hashes.

## Default file-based protocol (`--runner-protocol v1`)

The following sections describe runners that accept `--manifest <path>` and return a complete v1 response. The N03 protocol above uses its own request and response formats.

### 1. Developer → Network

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

### 2. Network → Developer

Write exactly one UTF-8 JSON object to stdout for a completed run. Send logs to stderr. Return the verified identity fields (`version`, `run_id`, `fixture`, `revision`, `sha`, `fixture_sha256`), `results` and `reset`. Unknown fields and duplicate keys are rejected.

- Return one measured [ProbeResult](../../../app/schemas/result.py) per selected ID in any order. Its expected result must match the referenced policy. Only PASS and FAIL are completed measurements.
- Keep the probe log, elapsed milliseconds and supporting evidence. For DENY, verify listener readiness, routing and the firewall counter. A timeout alone is inconclusive. Use UNREACHABLE for confirmed candidate-caused path failures. Treat unexplained infrastructure problems as errors.
- Restore the baseline even when a probe fails. Verify recovery before reporting `reset.verified = true` and include a nonblank `reset.evidence` log reference. For S1, recheck that T3 is allowed after restoration.
- Exit 0 when all selected measurements and recovery completed, including a measured FAIL. Exit 2 for invalid input, infrastructure failure or unverified recovery. Keep failure logs even when a complete response is unavailable.

Write nonempty evidence files under the directory containing `request.json` before exiting. Use paths relative to that directory for `reset.evidence` and each probe's `evidence` string or `evidence.log` field. For an actual DENY, supply the object form from the example with `listener_ready: true`, `route_ok: true` and a positive integer `drop_delta`. The adapter checks these fields and file presence. The Network Engineer remains responsible for the measurements and reset verification recorded in those files.

### 3. Developer checks the reply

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
