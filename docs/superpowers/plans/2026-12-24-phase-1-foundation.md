# Phase 1: Foundation Implementation Plan

> **For agentic workers:** use superpowers:executing-plans. Progress is recorded in `docs/DEVELOPMENT_LOG.md`.

**Goal:** one agreed event format, safe settings and automatic checks, before new behaviour is added.

**Architecture:** the backend accepts event versions 1.0 and 2.0 and stores both in one form. The edge program sends 2.0. Edge and backend stay separately installable, so their contract is enforced by a test, not a shared package.

**Tech stack:** existing Python, FastAPI, Pydantic, SQLite. New: Ruff (development only).

**Spec:** `docs/SYSTEM_ARCHITECTURE.md` section 7, `docs/IMPLEMENTATION_PLAN.md` Phase 1.

## Global constraints

- The 130 existing tests keep passing unchanged.
- Coordinates are never invented. Mobile heartbeats carry no position.
- Simulated data is marked `simulated` wherever it travels.
- No hardware access. Nothing is pushed.

## Review focus

1. An existing SQLite file from before this change opens and keeps its events.
2. An event with one coordinate missing is refused, not guessed.
3. A health event never reaches a rider.
4. A log line containing a key inside a longer message is still redacted.
5. A mobile node given roadside settings stops with a clear message.

## Tasks

1. **Event schema 2.0** (`backend/avyukt_backend/schemas.py`, `backend/tests/test_schema_v2.py`)
   - `EventV1` is the old format. `EventIn` is 2.0. Both offer `stored() -> dict`.
   - 2.0 adds `camera_id`, `severity`, `location_quality`, `location_accuracy_m`, `health_state`, `evidence`, `simulated`, optional coordinates, `mobile_camera`, `camera_health`, `node_health`, and a UUID `event_id`.
2. **Storage** (`backend/avyukt_backend/store.py`, `backend/tests/test_store_migration.py`)
   - Nullable positions, new columns, one-step upgrade of old files.
   - Health events and events without a position are excluded from rider search.
3. **Edge events and settings** (`events.py`, `node.py`, `edge/tests/test_settings.py`)
   - `severity(event_type, state, visibility_class, lane_occupied) -> str`.
   - `NodeConfig` gains `mode`, `camera_id`, `sample_fps`, `simulated`; mobile mode refuses roadside settings.
4. **Mock BMP280** (`sensors.py`, `mock_bmp280.py`, `edge/tests/test_mock_bmp280.py`)
   - Writes the same file a real bridge will, marked `simulated`.
5. **Structured logs** (`logs.py` on both sides, tests on both sides)
   - One JSON object per line. Known secrets replaced. No coordinates.
6. **Checks** (`ruff.toml`, `scripts/check_secrets.py`, `.github/workflows/checks.yml`)
7. **Documents** (README, `docs/API.md`, `.env.example`, `docs/DEVELOPMENT_LOG.md`)
