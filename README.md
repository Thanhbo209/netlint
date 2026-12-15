<p align="center">
  <img src="backend/docs/assets/netlint.svg" alt="Netlint logo" width="75" height="80" />
</p>

<h1 align="center">Netlint</h1>

<p align="center">
  <strong>Validate before you deploy.</strong><br />
  Review network configuration changes by rule, route, and attachment ID.
</p>

<p align="center">
  <a href="#quick-start"><strong>Run the demo</strong></a> ·
  <a href="lab/README.md">Network lab</a> ·
  <a href="backend/docs/Netlint_Project_Description.md">Project brief</a> ·
  <a href="backend/docs/Netlint_Roadmap.html">Roadmap</a>
</p>

<p align="center">
  <img src="https://img.shields.io/badge/Python-3.13%2B-3776AB?style=flat-square&logo=python&logoColor=white" alt="Python 3.13+" />
  <img src="https://img.shields.io/badge/Pydantic-v2-E92063?style=flat-square&logo=pydantic&logoColor=white" alt="Pydantic v2" />
  <img src="https://img.shields.io/badge/FastAPI-Health_API-009688?style=flat-square&logo=fastapi&logoColor=white" alt="FastAPI health endpoint" />
  <img src="https://img.shields.io/badge/Docker-Compose-2496ED?style=flat-square&logo=docker&logoColor=white" alt="Docker Compose" />
  <img src="https://img.shields.io/badge/Contract-v1.0-5265D4?style=flat-square" alt="Contract v1.0" />
</p>

---

## 💡 What problem does Netlint solve?

An order page can still load after a firewall change cuts the API off from PostgreSQL. The proposed configuration may be valid YAML, and the deleted rule no longer appears in it. How does a reviewer find the connection that disappeared?

Netlint compares an approved **baseline** with a **candidate** and shows both sides of each change. In the included example, it identifies the deleted rule as `F3` and recovers the original connection from the baseline — API to PostgreSQL over TCP port 5432.

**Current release · D02 / N02.** You can validate five linked YAML files, generate a JSON diff, and start a separate six-container lab. The lab has service listeners and fixed addresses. Inter-network routing, firewall enforcement, live connectivity tests, and automated deployment decisions are planned.

<a id="quick-start"></a>

## 🚀 Quick start

The configuration demo requires Git, Python 3.13 or newer, and [uv](https://docs.astral.sh/uv/). It runs locally without Docker, credentials, or a database.

```bash
git clone https://github.com/Thanhbo209/netlint.git
cd netlint/backend
uv sync --locked
uv run python -m app.engines.diff
```

The module loads [scenario S1](backend/contracts/v1/examples/S1), validates its references, and prints one change.
After `uv sync --locked`, `uv run backend` runs the same demo.

```json
[
  {
    "id": "F3",
    "op": "remove",
    "before": ["api", "db", "tcp", 5432],
    "after": null
  }
]
```

Follow that change through the input files. The [baseline](backend/contracts/v1/examples/S1/baseline.yaml) allows the connection through `F3`. The [candidate](backend/contracts/v1/examples/S1/candidate.yaml) removes it. [Policy P3](backend/contracts/v1/examples/S1/policies.yaml) still requires it, and [test T3](backend/contracts/v1/examples/S1/test-cases.yaml) identifies the connection to check.

> [!NOTE]
> The diff shows what changed in the configuration. Verifying that the API can still reach PostgreSQL requires a live test. The [sample result](backend/contracts/v1/examples/S1/validation-result.json) illustrates the initial `PENDING` state. Running the demo leaves that file unchanged.

## ⚙️ How it works

```mermaid
flowchart LR
    T["Topology"] --> L["YAML loader"]
    S["Baseline and candidate"] --> L
    P["Policies and test cases"] --> L
    L --> C["Pydantic contract"]
    C -->|"Valid references"| D["Compare by ID"]
    C -->|"Invalid reference"| E["Validation error"]
    D --> J["JSON diff"]
```

1. **Read the inputs.** The [YAML loader](backend/app/parsers/yaml_loader.py) requires exactly five YAML documents and rejects duplicate keys. The [JSON reader](backend/app/parsers/json_reader.py) checks the v1 result against the same fixture, including revisions, selected IDs, expected outcomes and probe status.
2. **Resolve references.** The [v1 contract](backend/app/schemas/contract.py) checks the topology ID, subnet membership, unique interface IPs, TCP port types and ranges, and references between documents. A probe pointing to a missing policy such as `P99` fails here.
3. **Compare stable IDs.** The [diff engine](backend/app/engines/diff.py) compares `routes`, `attachments`, and `allow` independently. It ignores mapping order, route destination order and revision labels. TCP source and destination remain directional. Renaming a rule produces a removal and an addition, even when its endpoints stay the same.

Required route and attachment IDs resolve against the baseline. This lets a reviewer see when the candidate removes a required resource. A missing reference in the baseline itself is a validation error.

### Use the Python API

From the `backend/` environment, you can inspect the validated models before computing the diff.

```python
from app.engines.diff import keyed_diff
from app.parsers.yaml_loader import yaml_loader
from app.schemas.contract import Contract

contract = Contract.model_validate(yaml_loader("S1"))
probe = contract.test_cases.tests["T3"]
flow = contract.policies.flows[probe.policy]

print(flow.src, flow.dst, flow.port, flow.expect)  # api db 5432 ALLOW
print(keyed_diff(contract.baseline, contract.candidate))
```

## 🐳 Network lab

The [Compose file](lab/compose.yaml) mirrors the [declared topology](backend/contracts/v1/examples/S1/topology.yaml). Each line below represents a shared internal bridge. The diagram shows which containers are attached to each network.

```mermaid
flowchart LR
    C["Client"] ---|edge| R["r1"]
    R ---|transit| F["fw"]
    F ---|dmz| W["Web · TCP 80"]
    F ---|app| A["API · TCP 8000"]
    F ---|data| B[("PostgreSQL · TCP 5432")]
```

### Start the optional lab

Use a Linux host or VM with Docker Engine and Docker Compose. Start from the repository root. Check the [subnet inventory](lab/README.md) for overlap with your existing networks first.

```bash
cd lab
docker compose config -q
docker compose pull
docker compose up -d --wait
docker compose ps
```

The lab publishes no service ports to the host. Check the two HTTP listeners from the `fw` container and database readiness from `db`.

For a repeatable check of all five bridges, each container's addresses and the three listeners, run `python3 verify.py` from `lab/` with PyYAML installed. See the [N02 verification log](backend/docs/Review-N02.txt).

```bash
docker compose exec fw wget -qO- http://10.42.10.10/health
docker compose exec fw wget -qO- http://10.42.20.10:8000/health
docker compose exec db pg_isready -h 10.42.30.10 -p 5432 -U postgres
```

Expect `web`, `api`, and `accepting connections`, respectively. These checks use directly attached networks. The six policy tests below still need routing and firewall configuration.

> [!WARNING]
> PostgreSQL stores lab data in `tmpfs`. Stopping the database container discards its data. Run `docker compose down` from `lab/` when you are finished.

### Expected connectivity

The [policy file](backend/contracts/v1/examples/S1/policies.yaml) defines the intended behavior. The table gives the expected outcomes for the baseline.

| Test | Policy | Source | Destination | TCP port | Expected |
| --- | --- | --- | --- | ---: | --- |
| T1 | P1 | Client | Web | 80 | ALLOW |
| T2 | P2 | Web | API | 8000 | ALLOW |
| T3 | P3 | API | PostgreSQL | 5432 | ALLOW |
| T4 | P4 | Web | PostgreSQL | 5432 | DENY |
| T5 | P5 | Client | PostgreSQL | 5432 | DENY |
| T6 | P6 | Client | API | 8000 | DENY |

## 🛠️ Tech stack

| Layer | Tools | Responsibility |
| --- | --- | --- |
| Configuration | Python, PyYAML, Pydantic v2 | Parse snapshots, validate references, and compare IDs |
| Health API | FastAPI, Uvicorn | Serve [`GET /v1/health`](backend/app/main.py) |
| Network lab | Docker Compose, BusyBox, PostgreSQL 17 | Provide isolated bridges, HTTP listeners, and a database |
| Development | uv, pytest, Ruff | Lock dependencies, run tests, and lint the backend |

## 🧪 Testing and code quality

Run these commands from `backend/`.

```bash
uv run python -m pytest -q
uv run ruff check app tests
```

The [unit tests](backend/tests/unit) cover schema constraints, cross-file references, topology consistency, and changes to routes, attachments, and firewall rules. The [integration tests](backend/tests/integration) exercise file readers and the health handler. Both suites run without the Docker lab.

To start the local health API, run `uv run uvicorn app.main:app --host 127.0.0.1 --port 8000` from `backend/`. Open [http://127.0.0.1:8000/v1/health](http://127.0.0.1:8000/v1/health) to see `{"ready":true}`. This endpoint only reports that the API responds.

## 🗺️ Roadmap

<!-- # Dev D02: link the six-day plan separately so the original milestone IDs remain traceable. -->
Open the [six-day Netlint v1 roadmap](backend/docs/Netlint_Roadmap_6_ngay.html) locally to track work from 15–20 December 2026, record test evidence and prepare for the 21 December submission deadline. The milestone IDs below refer to the original schedule.

<!-- # Dev D01: the team confirmed the six S1 files. Competition registration is tracked separately. -->
| Milestone | Deliverable | Status |
| --- | --- | --- |
| D01 / N01 | Shared v1 contract and S1 fixtures | Complete |
| D02 / N02 | Cross-file validation, ID-based diffs, and the Compose lab | Complete |
| D03 / N03 | Trace service dependencies and configure routing and firewall policy | Next |
| D04–D06 / N04–N06 | Run TCP probes, check policy, restore the lab, and gate a simulated deployment | Planned |
| D07 onward | Explain results in a dashboard and compare full and selective testing | Planned |

The next question for S1 is whether losing database access could also affect the Web service through its dependency on the API. The planned graph will use both snapshots so a deleted rule can still lead reviewers to affected services.

The evaluation will compare all six probes with a dependency-based selection on the same changes. It will record missed failures, probe counts, and end-to-end time, including lab restoration. With only six probes, selection may cost more time than it saves.

## 📚 Project and credits

Netlint is a **HUTECH IT Got Talent 2026** project in the Computer Networks and Communications category. The [project brief](backend/docs/Netlint_Project_Description.md) describes the five evaluation scenarios and measurement plan in Vietnamese.

Open the [interactive roadmap](backend/docs/Netlint_Roadmap.html) locally in a browser to explore the schedule, network design, and validation protocol. See the [lab guide](lab/README.md) for the network inventory, offline startup, and recorded N02 checks.

<!-- # Dev D02: point reviewers to the test evidence and the remaining registration check. -->
The [two-day review](backend/docs/Review-D02.md) records the fixes, test results and the remaining registration check.

**Contributors** · Thanh Pham and tmnhuttp · [Project history](https://github.com/Thanhbo209/netlint/commits/main/)
