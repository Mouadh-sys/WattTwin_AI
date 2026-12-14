# ADR-0004 Transport and the replayed run
Status: accepted. The backend runs a whole experiment synchronously on start (seeded, deterministic, fast) and stores
frames; the UI replays them. No WebSocket/SSE: replay is reproducible and verifiable against the run manifest hash.
Consequence: "live" values are a playback of a completed simulated run, stated in the UI.
