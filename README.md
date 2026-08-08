# Armenian Socratic Math Tutor

[![Tests](https://github.com/aram199922/SocraticTutor/actions/workflows/tests.yml/badge.svg)](https://github.com/aram199922/SocraticTutor/actions/workflows/tests.yml)

This demo tutors all six items in Armenian Grade 7 exercise 17: prime-factorizing
16, 36, 60, 96, 126, and 75. It uses a manually curated textbook knowledge
base, deterministic mathematical state, Gemini for natural Armenian phrasing,
and a post-generation final-answer leakage guard.

The interface includes problem selection, student-visible progress, textbook
source metadata, reset/next-problem controls, canonical-form checking, and a
solving → verification → finished state machine.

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

See [PRESENTATION.md](PRESENTATION.md). The interface includes an animated
factorization path, per-problem solved badges, a visible safety pipeline,
completion celebration, one-click rehearsal prompts, and a Gemini/Offline
presenter switch.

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

Add `--live` to include one end-to-end Gemini request. The same evaluator is
available from **Ներկայացնողի կառավարում → Ստուգել ամբողջ pipeline-ը** in the
web interface.

## Runtime separation

- `knowledge_base/prime_factorization/public.json` contains student-safe lesson
  context and exercises.
- `knowledge_base/prime_factorization/private_tutor.json` contains answers,
  misconceptions, and hint ladders. The complete private answer is never put in
  the Gemini prompt; it is used locally by the safety checker.
- `factorization_math.py` computes and checks the private mathematical state;
  Gemini is responsible for phrasing, not mathematical truth.
- `parse_book_colab.py` is an offline content-ingestion tool and is not needed
  while serving this manually curated demo.
