# Adding curriculum subjects and practice problems

The application separates reusable curriculum flow from subject-specific
mathematical truth:

```text
knowledge_base/catalog.json
        ↓
public theory → private checkpoints → generic TheoryLessonEngine
        ↓
registered deterministic practice adapter
        ↓
optional Gemini Armenian phrasing → safety validation → fallback
```

This leads to two extension paths.

## Add a curriculum-bounded Gemini-only subject

A subject intended only for `probabilistic_app.py` can declare:

```json
{
  "runtime_variants": ["probabilistic"],
  "curriculum_scope_path": "your_subject/scope.json"
}
```

The scope names a `current_topic_id` generated from `topics_6_9.json`, for
example `g7.c2.t2_8`, and lists curated prerequisites, allowed methods, future
topic IDs, and future methods. `CurriculumBoundaryCatalog` rejects prerequisites
that occur after the cutoff. Only prerequisites and allowed methods enter the
generation prompt; future concepts are reserved for the independent audit.

See `knowledge_base/polynomial_multiplication/` for the complete minimal
example. A new probabilistic practice shape also needs a loader branch in
`probabilistic_app.py`; it does not need a deterministic mathematics engine.

## Add another prime-factorization practice problem

This is a content-only change.

1. Add the public item to the supported exercise's `items` array in
   `knowledge_base/prime_factorization/public.json`.
2. Add the corresponding private `answer_latex` entry to the matching solution
   in `private_tutor.json`.
3. The current prime-factorization adapter computes the divisors, quotient
   path, canonical form, and verification locally. UI selector choices are
   derived from the exercise items, so no new button or callback is required.
4. Add the number to the all-items evaluation expectations and run the tests.

## Add or edit theory for the current subject

Theory is data-driven. Edit:

- `theory.json` for student-visible sections, examples, alternate authored
  explanations, checkpoint questions, and option labels.
- `theory_tutor.json` for correct option IDs and success/retry feedback.

Every public section requires:

```json
{
  "section_id": "stable_machine_id",
  "step_label_hy": "Կարճ փուլ",
  "title_hy": "Բաժնի վերնագիր",
  "explanation_hy": ["Պարբերություն 1", "Պարբերություն 2"],
  "example_hy": "Հանրային օրինակ",
  "key_point_hy": "Գլխավոր միտք",
  "alternate_explanation_hy": "Հեղինակային fallback բացատրություն",
  "checkpoint": {
    "checkpoint_id": "stable_checkpoint_id",
    "question_hy": "Մեկ ստուգիչ հարց",
    "options": [
      {"option_id": "a", "label_hy": "Տարբերակ Ա"},
      {"option_id": "b", "label_hy": "Տարբերակ Բ"}
    ]
  }
}
```

The private file must contain the same checkpoint ID:

```json
{
  "correct_option_id": "b",
  "success_hy": "Ինչու է սա ճիշտ։",
  "retry_hy": "Մեկ փոքր ուղղորդող հուշում։"
}
```

The generic runtime validates IDs, locks the next section until the checkpoint
passes, tracks progress, and provides Gemini/fallback “explain another way”
behavior without sending private checkpoint answers to Gemini.

## Add a genuinely different mathematics subject

1. Create a directory under `knowledge_base/`, containing:

   ```text
   public.json
   private_tutor.json
   theory.json
   theory_tutor.json
   ```

2. Register it in `knowledge_base/catalog.json`. Set stable `subject_id`, file
   paths, default exercise/item, and a `practice_adapter` name.

3. If the new subject uses an existing deterministic behavior, reference that
   registered adapter. If its mathematics is different, implement the
   `PracticeAdapter` contract in `practice_adapters.py` and register its factory
   with `register_practice_adapter()` in `curriculum.py`. The contract includes:

   - problem discovery and selector labels;
   - new/serialized/restored session handling;
   - deterministic `respond()` behavior and standardized reply metadata;
   - finished/progress semantics;
   - problem, source, progress, visualization, and celebration views;
   - seven optional presenter/demo scenario prompts that follow the selected problem;
   - `close()` for model-client cleanup.

   The reusable `app.py` shell calls only this boundary and contains no direct
   dependency on `TutorSession` or prime-factorization state fields.

4. Add strategy-specific correctness and leakage tests. Do not let Gemini
   decide mathematical correctness. Gemini may phrase a deterministic teaching
   decision, but every result must retain a safe authored fallback.

5. Restart the app. Every registered catalog subject automatically appears in
   the subject selector; no `app.py` change is required. Change
   `default_subject_id` only if the new subject should be the initial selection.

The `linear_equations_one_unknown` pack is the reference implementation of this
extension path: it uses a different session type, mathematical validator,
visual path, verification rule, leakage guard, and demo prompts while sharing
the same application shell.

## Stable saved-state keys

Practice state uses composite keys:

```text
subject_id:exercise_id:item_label
```

For example:

```text
prime_factorization:17:ե
```

This prevents labels such as `ա` from colliding across exercises and subjects.

## Required checks

```bash
python -m unittest discover -s tests -v
python evaluate_demo.py
python evaluate_exercise17.py
python pipeline_evaluation.py
```

The pipeline audit includes the curriculum catalog, theory checkpoints,
authored fallback, deterministic practice behavior, answer-leakage protection,
state transitions, UI persistence, and optional live Gemini integration.
