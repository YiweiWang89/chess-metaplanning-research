# Distributed Stockfish coordinator boundary

## What belongs in this repository

This research repository is the authoritative coordinator. It owns the private data
and is responsible for:

- reading the cleaned `moves_model` dataset;
- fingerprinting the exact source Parquet files and engine configuration;
- creating a content-derived job ID;
- generating opaque task IDs;
- dividing all tasks into deterministic, checksummed Parquet shards;
- retaining the private `task_id -> game_id + ply` reconstruction map;
- reporting provisional returned-result coverage;
- validating returned task IDs, shard membership, engine version, and settings;
- rejecting missing, unknown, duplicated, or incompatible results; and
- reconstructing `moves_stockfish` and `moves_model_enriched` only after complete
  validated coverage.

Coordinator artifacts are local and Git-ignored under:

```text
data/jobs/<job-id>/
├── job.json
├── shards/
├── results/
├── private/
│   ├── coordinator.json
│   ├── source-files.json
│   ├── task-map.parquet
│   └── task-secret.key
└── reconstructed/                 # created only after complete validation
```

The `private/` directory must never be distributed. It contains the mapping back to
research game and move identifiers. The task secret is retained for provenance and
must not be committed or published.

## What belongs in the future worker project

The worker will be a separate, small, cross-platform Python project. It should only:

- read `job.json` and assigned shard files;
- verify public checksums and the protocol version;
- locate and verify the approved Stockfish build;
- analyze `task_id`, `fen_before`, and `uci` rows;
- checkpoint and resume its assigned work;
- report local progress and timing; and
- return result Parquet plus a worker manifest.

The worker must not contain or receive player identifiers, Elo, clocks, decision time,
sampling fields, game results, source URLs, or the private reconstruction mapping. It
must not merge research datasets or decide whether the global job is complete.

## Shared public protocol

The handoff consists of:

- `job.json`, which freezes protocol, source fingerprint, task count, Stockfish major
  version, exact analysis settings, sharding algorithm, and shard checksums;
- assigned shard Parquet containing only `task_id`, `shard_id`, `fen_before`, and `uci`;
  and
- returned result Parquet containing `task_id`, `shard_id`, and the agreed Stockfish
  result fields.

Job IDs are derived from the source fingerprint, shard design, protocol, Stockfish
settings, and a fingerprint of the private task namespace. Recreating a specification
while its job is present reuses that job. If an entire job is deliberately removed and
recreated, it receives a new namespace and job ID, so results from the deleted mapping
cannot be mistaken for compatible results.

## Coordinator commands

Create a production job after choosing the shard count:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline job create --shards 1024
```

This hashes the authoritative `moves_model` files and writes task shards. It does not
run Stockfish. Do not distribute the entire job directory; distribute `job.json` and
only the assigned files from `shards/`.

Inspect result files returned under `data/jobs/<job-id>/results/`:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline job status --job-id <job-id>
```

Status counts are provisional because fast progress reporting does not fully validate
every task key. Complete validation occurs during reconstruction:

```powershell
.\.venv\Scripts\python.exe -m lichess_pipeline job reconstruct --job-id <job-id>
```

Reconstruction refuses partial or inconsistent coverage. Its default output is isolated
under `data/jobs/<job-id>/reconstructed/`; it does not overwrite the authoritative
behavioral dataset or existing local Stockfish smoke-test output.

## Current limitation

The coordinator protocol is implemented here, but the external worker is not. Returned
files must eventually follow the schema embedded in `job.json`. Worker packaging,
assignment bundles, live heartbeats, multi-process execution, and contributor-specific
manifests remain future worker-project tasks.
