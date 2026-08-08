# Tutor pipeline evaluation

- Generated: `2026-08-08T15:03:49.467936+00:00`
- Mode: `deterministic`
- Overall: **PASSED**
- Checks: **7 passed**, 0 failed, 1 skipped
- Runtime: 2737.2 ms

| Layer | Status | Evidence | Time |
|---|---:|---|---:|
| Public/private knowledge separation | PASS | 6/6 public prompts exclude private answers | 2.76 ms |
| Deterministic mathematical truth | PASS | 6/6 targets factorized into verified primes | 0.68 ms |
| Socratic tutoring policy | PASS | 90/90 Socratic scenarios passed | 25.8 ms |
| Final-answer leakage guard | PASS | 6/6 complete answers blocked; 6/6 partial hints allowed | 1.69 ms |
| Solve/verify state machine | PASS | solving → awaiting_verification → finished | 0.94 ms |
| Gemini outage fallback | PASS | simulated outage → deterministic_fallback; lesson remained available | 1.23 ms |
| Per-problem UI persistence | PASS | 126 solved → switch to 75 → return to restored solved state | 2703.96 ms |
| Live Gemini integration | SKIP | Run with --live or select Gemini mode in the app | 0.0 ms |
