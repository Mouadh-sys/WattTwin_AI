# ADR-0006 Agent as a separate, untrusted microservice
Status: accepted. The agent has its own process, DB and audit chain. It reaches the platform only via the gateway with
a least-privilege tool catalog (no PLC, approval, audit, threshold tools). Candidate parameters come from the
deterministic optimizer and are judged by an independent validator whose signed verdicts bind candidate id, setpoints and
config hash; the signature never leaves the backend. Agent output is validated (schema, value_refs, grounded numbers),
re-validated by the backend, and approved only by a human. Consequence: a compromised or hallucinating LLM can waste
effort but cannot produce an unvalidated recommendation (A3).
