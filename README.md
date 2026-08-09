# Armenian Socratic Math Tutor

[![Tests](https://github.com/aram199922/SocraticTutor/actions/workflows/tests.yml/badge.svg)](https://github.com/aram199922/SocraticTutor/actions/workflows/tests.yml)

An Armenian-language Socratic mathematics tutor for Grade 7. The project
contains two applications built on the same curriculum and learner workflow:

- `app.py` is the deterministic/hybrid application. Python checks the
  mathematics, controls progress, and selects the next teaching action. Gemini
  can phrase that approved action in natural Armenian.
- `probabilistic_app.py` is the Gemini-first comparison application. Gemini
  assesses the learner's work, chooses the teaching action, updates progress,
  and writes the response through a structured JSON contract.

Both applications include theory, checkpoints, guided practice, problem-level
session history, Armenian feedback, answer resistance, final verification, and
the ability to request one new Gemini-generated problem at a similar difficulty.

For the complete technical design, see [ARCHITECTURE.md](ARCHITECTURE.md).

## Current subjects

| Topic | `app.py` | `probabilistic_app.py` |
|---|---:|---:|
| Պարզ արտադրիչների վերլուծում | Yes | Yes |
| Մեկ անհայտով հավասարումներ | Yes | Yes |
| Բազմանդամների արտադրյալը | No | Yes |

The polynomial topic includes an explicit Grade 7 §2.8 curriculum boundary and
an independent Gemini audit of learner-facing responses.

## How the two applications differ

| Responsibility | Deterministic/hybrid | Probabilistic |
|---|---|---|
| Mathematical assessment | Python rules and exact arithmetic | Gemini |
| Teaching-action selection | Python state machine | Gemini |
| Session phase and completion | Python | Gemini structured output |
| Armenian response | Gemini phrasing or authored fallback | Gemini |
| Authored practice without an API key | Fully supported | Not supported |
| Additional problem generation | Gemini required | Gemini required |
| Polynomial curriculum audit | Not applicable | Gemini auditor plus safe fallback |

The deterministic application intentionally supports curated mathematical
paths and recognizable input formats. It is predictable but conservative with
unrestricted Armenian prose or unfamiliar equivalent solution paths. The
probabilistic application is more flexible with natural language, but its
mathematical judgment is model-based.

## Requirements

- Python 3.12
- `pip`
- A modern browser
- A Gemini API key for:
  - all functionality in `probabilistic_app.py`;
  - generated additional problems in either application;
  - optional Armenian rephrasing and alternate explanations in `app.py`.

The authored theory and deterministic authored practice in `app.py` work
without a Gemini key.

## 1. Download the project

With Git:

```bash
git clone https://github.com/aram199922/SocraticTutor.git
cd SocraticTutor
```

If you received the project as a ZIP file, extract it and enter the directory
that contains `app.py`:

```bash
cd /path/to/SocraticTutor
```

Verify that you are in the correct directory:

```bash
ls app.py probabilistic_app.py requirements.txt
```

On Windows PowerShell:

```powershell
Get-ChildItem app.py, probabilistic_app.py, requirements.txt
```

## 2. Verify Python

The repository's `.python-version` is `3.12`.

Linux or macOS:

```bash
python3.12 --version
```

Windows PowerShell:

```powershell
py -3.12 --version
```

If `python3.12` is unavailable but `python3` already reports Python 3.12, use
`python3` in the commands below.

If `pyenv` reports that version `3.12` is not installed, either install it with
your normal Python/pyenv setup or temporarily select an installed compatible
3.12 release before creating the virtual environment.

## 3. Create and activate a virtual environment

### Linux or macOS

```bash
python3.12 -m venv .venv
source .venv/bin/activate
```

### Windows PowerShell

```powershell
py -3.12 -m venv .venv
.venv\Scripts\Activate.ps1
```

If PowerShell blocks activation for the current shell, run:

```powershell
Set-ExecutionPolicy -Scope Process -ExecutionPolicy Bypass
.venv\Scripts\Activate.ps1
```

### Windows Command Prompt

```bat
py -3.12 -m venv .venv
.venv\Scripts\activate.bat
```

After activation, the command prompt normally begins with `(.venv)`. Confirm
that the active interpreter belongs to the environment:

```bash
python --version
python -m pip --version
```

To leave the environment later:

```bash
deactivate
```

## 4. Install dependencies

With the virtual environment active:

```bash
python -m pip install --upgrade pip
python -m pip install -r requirements.txt
```

`requirements.txt` includes `requirements-demo.txt`, which installs:

- `gradio`;
- `google-genai`;
- `python-dotenv`;
- `pydantic`.

Verify the installation:

```bash
python -c "import gradio, pydantic, dotenv; from google import genai; print('Dependencies OK')"
```

## 5. Configure Gemini

Create the local environment file:

### Linux or macOS

```bash
cp .env.example .env
```

### Windows PowerShell

```powershell
Copy-Item .env.example .env
```

Open `.env` and replace the example value:

```text
GEMINI_API_KEY=your_real_google_ai_studio_key
```

Do not add quotation marks around the key. Do not commit `.env` to Git.

If you only want to use the deterministic offline features of `app.py`, use an
empty value:

```text
GEMINI_API_KEY=
```

The probabilistic application and “Ստանալ նոր խնդիր” require a real key.

## 6. Run the deterministic/hybrid application

With the virtual environment active:

```bash
python app.py
```

Open:

<http://127.0.0.1:7860>

### What works without Gemini

- all authored theory sections;
- deterministic theory checkpoint checking;
- authored prime-factorization practice;
- authored equation practice;
- deterministic progress and completion;
- authored Socratic hints and safe fallbacks.

### What requires Gemini

- “Ստանալ նոր խնդիր”;
- Gemini Armenian phrasing;
- Gemini-generated alternative theory explanations.

When Gemini is unavailable during an authored practice exchange, `app.py`
continues with its deterministic Armenian fallback. Newly generated exercises
cannot be created without Gemini.

Stop the server with `Ctrl+C`.

## 7. Run the probabilistic application

Confirm that `.env` contains a valid `GEMINI_API_KEY`, then run:

```bash
python probabilistic_app.py
```

Open:

<http://127.0.0.1:7861>

This application requires Gemini because the model performs:

- practice assessment;
- teaching-action selection;
- progress and completion decisions;
- theory checkpoint assessment;
- alternative explanations;
- generated additional problems;
- the polynomial curriculum-boundary audit.

If the key is missing or invalid, the interface can load, but model-dependent
actions will return an Armenian retry/error message.

Stop the server with `Ctrl+C`.

## 8. Run both applications at the same time

Use two terminals from the project directory.

Terminal 1:

```bash
source .venv/bin/activate
python app.py
```

Terminal 2:

```bash
source .venv/bin/activate
python probabilistic_app.py
```

Then open:

- deterministic/hybrid: <http://127.0.0.1:7860>
- probabilistic: <http://127.0.0.1:7861>

On Windows, replace the activation command with:

```powershell
.venv\Scripts\Activate.ps1
```

## 9. Select the initial subject and stage

Supported subject IDs are:

```text
prime_factorization
linear_equations_one_unknown
polynomial_multiplication
```

Supported stages are:

```text
theory
practice
```

The polynomial subject is available only in `probabilistic_app.py`.

### Linux or macOS

Start directly in equation practice:

```bash
TUTOR_DEFAULT_SUBJECT=linear_equations_one_unknown \
TUTOR_DEFAULT_STAGE=practice \
python app.py
```

Start directly in polynomial practice:

```bash
TUTOR_DEFAULT_SUBJECT=polynomial_multiplication \
TUTOR_DEFAULT_STAGE=practice \
python probabilistic_app.py
```

### Windows PowerShell

```powershell
$env:TUTOR_DEFAULT_SUBJECT="linear_equations_one_unknown"
$env:TUTOR_DEFAULT_STAGE="practice"
python app.py
```

Remove the temporary values with:

```powershell
Remove-Item Env:TUTOR_DEFAULT_SUBJECT
Remove-Item Env:TUTOR_DEFAULT_STAGE
```

## 10. Use a custom host or port

Both applications support Gradio's server environment variables.

Linux or macOS example:

```bash
GRADIO_SERVER_NAME=0.0.0.0 \
GRADIO_SERVER_PORT=8080 \
python app.py
```

Windows PowerShell example:

```powershell
$env:GRADIO_SERVER_NAME="0.0.0.0"
$env:GRADIO_SERVER_PORT="8080"
python app.py
```

Use `0.0.0.0` only when the server must be reachable from outside the local
machine. Configure the host firewall and network access appropriately.

## 11. Generate an additional problem

1. Enter the practice stage.
2. Open “Ընտրիր խնդիրը”.
3. Select “Ստանալ նոր խնդիր”.
4. Wait for the Armenian generation message to disappear.
5. The dropdown will contain exactly one new entry such as “Նոր խնդիր 1”.

Gemini creates the public task plus a private solution, verification, reasoning,
and three to five Socratic hints. The next difficulty remains similar or rises
by one level, with a maximum level of 3.

Generated problems are stored only in the current Python process. They
disappear when the server restarts and are not persisted to JSON or a database.
The current generation path validates the structured response shape but does
not independently prove the mathematical correctness of the generated problem
before it is shown.

## 12. Run with Docker

Build the image:

```bash
docker build -t armenian-socratic-tutor .
```

### Deterministic/hybrid app without Gemini

```bash
docker run --rm -p 7860:7860 armenian-socratic-tutor
```

Open <http://127.0.0.1:7860>.

### Deterministic/hybrid app with Gemini

```bash
docker run --rm \
  -p 7860:7860 \
  --env-file .env \
  armenian-socratic-tutor
```

### Probabilistic app with Gemini

The image defaults to `app.py`, so override the command and the internal port:

```bash
docker run --rm \
  -p 7861:7861 \
  --env-file .env \
  -e GRADIO_SERVER_PORT=7861 \
  armenian-socratic-tutor \
  python probabilistic_app.py
```

Open <http://127.0.0.1:7861>.

## 13. Run tests

The default unit suite does not require live Gemini calls:

```bash
python -m unittest discover -s tests -v
```

Run the smaller evaluation commands:

```bash
python evaluate_demo.py
python evaluate_exercise17.py
```

Run the complete offline pipeline evaluation and write reproducible reports:

```bash
python pipeline_evaluation.py \
  --json evaluation/latest_pipeline_report.json \
  --markdown evaluation/latest_pipeline_report.md
```

Include live Gemini evaluation only when `.env` contains a valid key:

```bash
python evaluate_demo.py --live
python pipeline_evaluation.py --live \
  --json evaluation/latest_pipeline_report_live.json \
  --markdown evaluation/latest_pipeline_report_live.md
```

## 14. Presentation preparation

Run the preflight:

```bash
python presentation_check.py
```

Require live Gemini readiness:

```bash
python presentation_check.py --require-gemini
```

See [PRESENTATION.md](PRESENTATION.md) for the demo script and
[ARCHITECTURE.md](ARCHITECTURE.md) for the complete technical explanation.

For a side-by-side presentation, start both apps as described above and keep
these browser tabs open:

- <http://127.0.0.1:7860>
- <http://127.0.0.1:7861>

## 15. Troubleshooting

### `pyenv: version '3.12' is not installed`

The repository requests Python 3.12 through `.python-version`. Install a Python
3.12 release with your normal Python manager, or select an already installed
3.12 interpreter before running the setup commands.

List pyenv versions:

```bash
pyenv versions
```

### `ModuleNotFoundError`

The virtual environment is probably inactive or its dependencies were not
installed:

```bash
source .venv/bin/activate
python -m pip install -r requirements.txt
```

### Gemini key error

Check that the key is present without printing it:

```bash
python -c "import os; from dotenv import load_dotenv; load_dotenv(); print('Gemini key configured:', bool(os.getenv('GEMINI_API_KEY')))"
```

If this prints `False`, correct `.env` and restart the application.

### Port already in use

Choose another port:

```bash
GRADIO_SERVER_PORT=7862 python app.py
```

### The probabilistic app loads but cannot answer

It has no offline assessment engine. Confirm the Gemini key, internet access,
API quota, and model availability, then restart it.

### “Ստանալ նոր խնդիր” fails in `app.py`

Authored deterministic exercises work offline, but new-problem generation does
not. Add a valid Gemini key and restart the server.

### A generated problem disappeared

This is expected after a server restart. Generated problem specifications are
kept in process memory only.

### A generated formula displays incorrectly

Restart with the latest code and generate a fresh problem. Old generated
problems are not persisted, and the current UI renders visible formulas through
Gradio's math Markdown rather than showing raw delimiters.

## 16. Curriculum and source organization

`knowledge_base/catalog.json` registers every subject and its files.

Each topic normally contains:

- `public.json` — learner-safe problems, rules, vocabulary, and sources;
- `private_tutor.json` — solutions, misconceptions, reasoning, and hints;
- `theory.json` — learner-safe explanations, examples, and checkpoint options;
- `theory_tutor.json` — correct checkpoint options and authored feedback;
- optional `scope.json` — allowed and future curriculum methods.

Important runtime modules:

- `curriculum.py` loads the catalog and deterministic theory runtime;
- `practice_adapters.py` separates the reusable UI from topic engines;
- `tutor_engine.py` handles deterministic prime-factorization practice;
- `equation_tutor.py` handles the curated deterministic equation path;
- `factorization_math.py` parses and verifies factorization expressions;
- `generated_practice.py` calls Gemini for additional problems;
- `leakage_guard.py` detects equivalent private factorization answers;
- `curriculum_boundary.py` validates the ordered curriculum cutoff;
- `probabilistic_app.py` contains the Gemini-first tutor and audit flow.

See [ADDING_SUBJECTS.md](ADDING_SUBJECTS.md) for the subject-extension contract.

## 17. Data and privacy notes

- There is no account system or persistent learner database.
- Browser/server session state is temporary.
- Generated problems exist only in server process memory.
- Private answers are separated from public problem files and are not displayed
  in the normal learner interface.
- The probabilistic tutor sends private teacher context to Gemini so the model
  can assess the learner's work.
- Never commit `.env` or expose the Gemini API key in screenshots, logs, or
  presentation materials.

This repository is a working educational prototype. Review Gemini-generated
problems and model behavior before classroom deployment.
