# Status and plan

> **Superseded on 2026-12-24** by [IMPLEMENTATION_PLAN.md](./IMPLEMENTATION_PLAN.md) and
> [DEVELOPMENT_LOG.md](./DEVELOPMENT_LOG.md). Kept as the record of the first prototype.

The project folder was empty on 2026-12-22. Everything here was built from the
specification.

| Phase | State |
|---|---|
| 1. Video input and camera health | Done in software; phone stream untested |
| 2. Visibility | Done; accuracy unmeasured |
| 3. Stationary obstruction | Done; accuracy unmeasured |
| 4. Events and backend | Done |
| 5. Direction matching | Done, without a road map |
| 6. Rider alerts | Done as a web app; untested on a phone |
| 7. Console and end-to-end demo | Done |
| 8. Final validation | Needs hardware and real footage |

## Decisions

- **One backend process with SQLite**, not PostgreSQL and Redis. It needs no setup
  and suits a few nodes. Storage is confined to `store.py`.
- **YOLOX-nano** for detection: small, and Apache 2.0 licensed. OpenCV runs it, so
  no other machine-learning package is needed.
- **A simple overlap tracker.** The camera is fixed and the objects of interest are
  still, so nothing heavier has been needed.
- **Rider web app** served by the backend, for the quickest route to a demo.
- **When in doubt, say so.** Faults, doubtful fog and unclear direction are shown as
  unknown or uncertain. A hazard hidden by fog expires instead of being cleared.
- **No project `CLAUDE.md`**, because the owner's global rules forbid it.

## Next

1. Connect a real phone camera and record clips from its position.
2. Run the demo clip on the UNO Q and measure speed, memory and temperature.
3. Label the clips, tune the thresholds and report accuracy.
4. Put the backend behind HTTPS and try the rider page on a phone, on foot first.
5. BMP280 sketch and bridge program.
