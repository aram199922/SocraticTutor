# Armenian Socratic Math Tutor

[![Tests](https://github.com/aram199922/SocraticTutor/actions/workflows/tests.yml/badge.svg)](https://github.com/aram199922/SocraticTutor/actions/workflows/tests.yml)

The hybrid demo contains two Armenian Grade 7 subjects: six prime-factorization
problems and three one-unknown equation problems. Each subject has its own
four-part theory path, deterministic mathematical state, Socratic practice
adapter, Gemini Armenian phrasing, and post-generation answer-leakage guard.

The subject selector switches the theory, practice problems, visual progress,
and one-click test scenarios together. Every theory section has an authored
explanation, checkpoint, and safe “explain another way” action. Learners can
follow theory first, while presenters can enter practice directly to test wrong
steps, correct steps, conceptual questions, answer resistance, and verification.

Curriculum discovery and theory are data-driven through
`knowledge_base/catalog.json`. Practice mathematics is provided by registered
deterministic adapters. See [ADDING_SUBJECTS.md](ADDING_SUBJECTS.md) for the
extension contract.

## Quick start

Requirements: Python 3.12 and a browser. A Gemini API key is optional; without
one, the application automatically uses its deterministic Offline mode.

```bash
git clone https://github.com/aram199922/SocraticTutor.git
cd SocraticTutor

python3.12 -m venv .venv
source .venv/bin/activate
python -m pip install --upgrade pip
python -m pip install -r requirements.txt

cp .env.example .env
# Optionally edit .env and add your Gemini API key.

python app.py
```

Open <http://127.0.0.1:7860>.

## AI-led comparison version

The safe hybrid tutor above uses deterministic mathematics and lets Gemini
rephrase an already approved teaching action. A second, deliberately
probabilistic baseline delegates mathematical assessment, teaching intent,
progress, completion, theory-checkpoint feedback, and Armenian response
generation to Gemini:

```bash
source .venv/bin/activate
python probabilistic_app.py
```

Open <http://127.0.0.1:7861>. This version requires `GEMINI_API_KEY`; it has no
offline mathematical tutor or deterministic answer-leakage replacement. It
sends the selected problem's private solution to Gemini so the model can judge
the learner's work. Its Armenian learner interface mirrors the main app with
subject selection, four-part theory, checkpoints, alternative explanations,
practice progress, quick scenarios, and completion feedback. Technical model
fields stay out of the learner view. It remains an honest AI-only baseline
against the production hybrid architecture and does not replace `app.py`.

The Gemini-first app also includes a curriculum-aware third subject:
**Grade 7 §2.8 — Բազմանդամների արտադրյալը**. Its three textbook exercises use
a reviewed knowledge cutoff loaded from `topics_6_9.json` and
`knowledge_base/polynomial_multiplication/scope.json`. The response generator
sees only allowed prerequisites and methods. A separate Gemini call audits each
practice response; an unsafe response is regenerated once and never added to
the learner-visible history. The learner status card displays the §2.8 cutoff,
approved method, audit evidence, and whether regeneration was needed.

Launch directly into this curriculum-boundary demonstration with:

```bash
TUTOR_DEFAULT_SUBJECT=polynomial_multiplication \
TUTOR_DEFAULT_STAGE=practice \
python probabilistic_app.py
```

For a direct rehearsal start, optional environment variables select the landing
subject and stage:

```bash
TUTOR_DEFAULT_SUBJECT=linear_equations_one_unknown \
TUTOR_DEFAULT_STAGE=practice \
python app.py
```

On Windows PowerShell, activate the environment with:

```powershell
.venv\Scripts\Activate.ps1
```

## Run with Docker

```bash
git clone https://github.com/aram199922/SocraticTutor.git
cd SocraticTutor
docker build -t socratic-tutor .
docker run --rm -p 7860:7860 socratic-tutor
```

To enable live Gemini responses:

```bash
cp .env.example .env
# Add your key to .env, then:
docker run --rm -p 7860:7860 --env-file .env socratic-tutor
```

Open <http://127.0.0.1:7860>.

For a presentation-safe preflight and the exact five-minute demo sequence:

```bash
python presentation_check.py
```

Add `--require-gemini` when the presentation specifically requires live API
mode; without it, the preflight also accepts the fully functional Offline mode.

See [PRESENTATION.md](PRESENTATION.md). The interface includes animated
factorization and equation paths, per-problem solved badges, a visible safety
pipeline, completion celebrations, an always-open scenario test panel, and a
Gemini/Offline presenter switch.

For live Gemini mode, the local `.env` must contain:

```text
GEMINI_API_KEY=your_key
```

If Gemini is unavailable, the tutor automatically uses its curated Armenian
hint ladder instead of breaking the conversation.

## Evaluate

The default evaluation makes no API calls:

```bash
python evaluate_demo.py
python evaluate_exercise17.py
python -m unittest discover -s tests -v
```

To evaluate live Gemini responses as well:

```bash
python evaluate_demo.py --live
```

To audit the complete pipeline layer by layer and generate evidence artifacts:

```bash
python pipeline_evaluation.py \
  --json evaluation/latest_pipeline_report.json \
  --markdown evaluation/latest_pipeline_report.md
```

Add `--live` to include end-to-end Gemini requests for both practice adapters.
Evaluation remains a command-line workflow and is not shown in the learner UI.

## Runtime separation

- `knowledge_base/prime_factorization/public.json` contains student-safe lesson
  context and exercises.
- `knowledge_base/prime_factorization/private_tutor.json` contains answers,
  misconceptions, and hint ladders. The complete private answer is never put in
  the Gemini prompt; it is used locally by the safety checker.
- `knowledge_base/prime_factorization/theory.json` contains public explanations,
  examples, and checkpoint options.
- `knowledge_base/prime_factorization/theory_tutor.json` keeps checkpoint answer
  IDs and authored feedback outside the theory rephrasing prompt.
- `knowledge_base/linear_equations_one_unknown/` contains the corresponding
  public/private theory and practice files for the second subject.
- `knowledge_base/polynomial_multiplication/` contains the curated §2.8 theory,
  three textbook exercises, private solutions, hint ladders, and the explicit
  prerequisite/future-concept boundary used by the Gemini-first app.
- `curriculum_boundary.py` validates the §2.8 scope against the ordered
  Grade 6–9 map in `topics_6_9.json` and produces separate generation and audit
  contexts so future-topic names are not sent to the response generator.
- `factorization_math.py` computes and checks the private mathematical state;
  Gemini is responsible for phrasing, not mathematical truth.
- `equation_tutor.py` validates equivalent transformations, fractional roots,
  and substitution-based verification for one-unknown equations.
- `parse_book_colab.py` is an offline content-ingestion tool and is not needed
  while serving this manually curated demo.
- `curriculum.py` loads the subject catalog, validates public/private theory
  checkpoints, and routes practice through an explicit deterministic adapter.
- `practice_adapters.py` defines the complete app-facing practice contract and
  both current implementations. A new subject adapter supplies its
  own sessions, views, deterministic response logic, and progress semantics;
  `app.py` remains unchanged.
