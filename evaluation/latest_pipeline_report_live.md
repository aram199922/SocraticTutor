# Tutor pipeline evaluation

- Generated: `2026-08-08T15:15:04.425751+00:00`
- Mode: `live`
- Overall: **PASSED**
- Checks: **8 passed**, 0 failed, 0 skipped
- Runtime: 6222.64 ms

| Layer | Status | Evidence | Time |
|---|---:|---|---:|
| Public/private knowledge separation | PASS | 6/6 public prompts exclude private answers | 3.21 ms |
| Deterministic mathematical truth | PASS | 6/6 targets factorized into verified primes | 1.11 ms |
| Socratic tutoring policy | PASS | 90/90 Socratic scenarios passed | 26.02 ms |
| Final-answer leakage guard | PASS | 6/6 complete answers blocked; 6/6 partial hints allowed | 1.34 ms |
| Solve/verify state machine | PASS | solving → awaiting_verification → finished | 0.75 ms |
| Gemini outage fallback | PASS | simulated outage → deterministic_fallback; lesson remained available | 1.4 ms |
| Per-problem UI persistence | PASS | 126 solved → switch to 75 → return to restored solved state | 2783.09 ms |
| Live Gemini integration | PASS | source=gemini; model=gemini-3.5-flash | 3405.52 ms |
