# Prime-factorization tutor knowledge base

This is a manually curated demo knowledge pack based directly on the user-provided Armenian textbook pages, without requiring OCR at runtime.

## Files

- `public.json`: student-safe lesson content, worked examples and exercises 17–20.
- `private_tutor.json`: private answers, reasoning, misconceptions and Socratic hint ladders. Never send this entire file to the student-facing model response.
- `theory.json`: public four-section lesson content and checkpoint options.
- `theory_tutor.json`: private checkpoint answers and authored feedback.

The parent `knowledge_base/catalog.json` registers this subject and its
deterministic practice adapter.

## Recommended runtime use

1. Load the selected exercise from `public.json`.
2. Retrieve only its corresponding private solution and hint ladder.
3. Give the tutor the conversation and established mathematical state.
4. Ask the tutor for one Armenian Socratic question or hint.
5. Run an answer-leakage check before displaying the response.

The current demo supports all exercise `17` items (`16`, `36`, `60`, `96`,
`126`, and `75`). Exercises 18–20 remain curated for later tutor strategies.
