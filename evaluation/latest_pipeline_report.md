# Tutor pipeline evaluation

- Generated: `2026-08-08T17:23:56.367082+00:00`
- Mode: `deterministic`
- Overall: **PASSED**
- Checks: **9 passed**, 0 failed, 1 skipped
- Runtime: 7371.39 ms

| Layer | Status | Evidence | Time |
|---|---:|---|---:|
| Public/private knowledge separation | PASS | 6/6 public prompts exclude private answers | 6.84 ms |
| Deterministic mathematical truth | PASS | 6/6 targets factorized into verified primes | 1.62 ms |
| Socratic tutoring policy | PASS | 90/90 Socratic scenarios passed | 53.84 ms |
| Final-answer leakage guard | PASS | 6/6 complete answers blocked; 6/6 partial hints allowed | 3.23 ms |
| Theory lesson and checkpoints | PASS | 2/2 subjects gated; 8/8 theory checkpoints passed; simulated outages used authored explain-again fallbacks | 9.44 ms |
| One-unknown equation tutor | PASS | 3/3 equations solved and verified; 3/3 public contexts exclude roots; answer request resisted; wrong transformation repaired | 9.16 ms |
| Solve/verify state machine | PASS | solving → awaiting_verification → finished | 1.6 ms |
| Gemini outage fallback | PASS | simulated outage → deterministic_fallback; lesson remained available | 3.15 ms |
| Per-problem UI persistence | PASS | 126 solved → switch to 75 → restored; equation progress stored under an isolated subject key | 7282.2 ms |
| Live Gemini integration | SKIP | Run with --live or select Gemini mode in the app | 0.0 ms |
