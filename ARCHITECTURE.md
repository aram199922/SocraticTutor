# Armenian Socratic Mathematics Tutor — System Architecture

## 1. Purpose

This project is an Armenian-language Socratic mathematics tutor for Grade 7.
It teaches a short theory lesson, checks the learner at each checkpoint, and
then guides the learner through practice without immediately revealing the
final answer.

The repository contains two deliberately different tutor architectures:

1. `app.py` — a deterministic/hybrid tutor. Python decides whether the
   learner's mathematics is correct, controls progress, and selects the next
   teaching action. Gemini may phrase that already-approved action in natural
   Armenian.
2. `probabilistic_app.py` — an LLM-first comparison tutor. Gemini evaluates the
   mathematics, chooses the teaching action, updates progress, and writes the
   Armenian reply. Python supplies context, requires structured output, applies
   limited output guards, stores state, and renders the interface.

Both applications use the same data-driven curriculum files and nearly the
same learner workflow. This makes the difference between deterministic and
probabilistic decision-making visible in a fair comparison.

## 2. Architecture at a glance

```mermaid
flowchart TB
    L[Learner in browser] --> UI[Gradio interface]
    UI --> C[Curriculum catalog]
    C --> PUB[Public lesson and problem JSON]
    C --> PRIV[Private answers, misconceptions, and hints]

    UI --> D{Selected application}
    D -->|app.py| DA[Practice adapter]
    DA --> PY[Deterministic Python math engine]
    PY --> ACT[Approved teaching action]
    ACT -->|API key available| G1[Gemini Armenian phrasing]
    ACT -->|offline or invalid model reply| FB[Authored safe response]
    G1 --> V[Local response validation]
    V -->|valid| OUT[Armenian Socratic reply]
    V -->|invalid| FB
    FB --> OUT

    D -->|probabilistic_app.py| PT[ProbabilisticTutor]
    PT --> G2[Gemini structured assessment and reply]
    G2 --> PG[Generated-problem privacy guard]
    PG --> CA[Optional curriculum-boundary audit]
    CA --> OUT

    OUT --> UI
```

The central architectural question is: **who owns the mathematical and
pedagogical decision?**

| Responsibility | `app.py` | `probabilistic_app.py` |
|---|---|---|
| Load curriculum | Python | Python |
| Check authored theory answers | Python | Gemini |
| Assess learner mathematics | Python | Gemini |
| Choose next hint/action | Python | Gemini |
| Update solving phase | Python | Gemini output trusted by Python |
| Produce Armenian wording | Gemini when available; authored fallback otherwise | Gemini |
| Work without Gemini for authored content | Yes | No |
| Generate additional problems | Gemini | Gemini |
| Check generated problem mathematically before use | No independent generation-time verifier | No independent generation-time verifier |
| Check learner work on generated problem | Deterministic Python engine | Gemini |
| Local answer-leakage protection | Deterministic response validation; generated-problem guard | Generated-problem guard |
| Curriculum cutoff audit | Not used | Used for subjects with a `scope.json` file |

## 3. Repository structure

```text
.
├── app.py                         # Deterministic/hybrid Gradio application
├── probabilistic_app.py           # Gemini-first comparison application
├── curriculum.py                  # Catalog, adapter registry, theory engine
├── practice_adapters.py           # Common practice UI/engine contract
├── tutor_engine.py                # Deterministic prime-factorization tutor
├── equation_tutor.py              # Deterministic equation tutor
├── factorization_math.py          # Pure factorization parsing and assessment
├── generated_practice.py          # Gemini problem generation and in-memory specs
├── leakage_guard.py               # Equivalent-answer leakage detection
├── curriculum_boundary.py         # Grade/topic order and scope validation
├── topics_6_9.json                # Ordered Grade 6–9 curriculum map
├── knowledge_base/
│   ├── catalog.json               # Subject registry and file locations
│   ├── prime_factorization/
│   ├── linear_equations_one_unknown/
│   └── polynomial_multiplication/
├── tests/                          # Unit and integration tests
├── pipeline_evaluation.py         # Reproducible layered evaluation
├── evaluation/                    # Saved evaluation artifacts
├── requirements-demo.txt          # Runtime dependencies
├── Dockerfile                     # Container for app.py on port 7860
└── README.md                       # Setup and usage instructions
```

## 4. Technology stack

| Layer | Technology | Role |
|---|---|---|
| UI | Gradio 6 | Browser interface, events, chat, state components |
| Application | Python 3.12 | Runtime, deterministic logic, data loading, orchestration |
| LLM | Google Gemini through `google-genai` | Armenian phrasing, probabilistic assessment, and problem generation |
| Schemas | Pydantic 2 | Validation of Gemini's structured JSON responses |
| Curriculum | JSON | Public theory, public problems, private solutions, hints, scope |
| Configuration | `.env` / environment variables | Gemini key and initial subject/stage |
| Tests | `unittest` | Mathematical, state, safety, generation, and UI-function checks |
| Packaging | Docker | Reproducible deployment of the deterministic/hybrid app |

The configured Gemini model in the current code is `gemini-3.5-flash`.

## 5. Curriculum and knowledge architecture

### 5.1 Catalog

`knowledge_base/catalog.json` is the root registry. Every subject defines:

- a stable `subject_id`;
- Armenian title and description;
- grade;
- practice adapter name;
- public practice file;
- private practice-support file;
- public theory file;
- private theory-support file;
- default exercise and problem;
- supported application variants;
- an optional curriculum-scope file.

`CurriculumCatalog` resolves these paths and rejects paths that escape the
`knowledge_base` directory. It also validates the catalog schema version.

### 5.2 Public/private split

Each topic separates learner-safe content from teacher-only content.

Public files contain:

- task statements;
- learning objectives;
- vocabulary and definitions;
- lesson rules;
- theory explanations and examples;
- checkpoint questions and options;
- textbook source metadata.

Private files contain:

- final answers;
- worked reasoning;
- verification expressions;
- ordered hint ladders;
- common misconceptions;
- correct checkpoint option IDs and feedback;
- Socratic response policy.

The split prevents the UI from displaying answers as part of the problem
description. For the apple-scale word problem, the equation itself is also
private until the learner formulates it.

### 5.3 Current subjects

| Subject ID | Armenian topic | Availability | Practice engine |
|---|---|---|---|
| `prime_factorization` | Պարզ արտադրիչների վերլուծում | Both apps | Deterministic prime engine or Gemini-first tutor |
| `linear_equations_one_unknown` | Մեկ անհայտով հավասարումներ | Both apps | Deterministic equation engine or Gemini-first tutor |
| `polynomial_multiplication` | Բազմանդամների արտադրյալը | Probabilistic app | Gemini-first tutor with §2.8 boundary audit |

Polynomial multiplication is intentionally enabled only for the probabilistic
variant in the catalog.

## 6. Deterministic/hybrid architecture — `app.py`

### 6.1 Application composition

At startup, `app.py`:

1. loads `CurriculumCatalog`;
2. selects subjects enabled for the `hybrid` runtime;
3. creates one practice adapter per subject;
4. creates one `TheoryLessonEngine` per subject;
5. chooses the default subject and learning stage from environment variables;
6. builds the Gradio components and event graph.

The UI talks to the `PracticeAdapter` protocol instead of directly talking to a
subject-specific engine. This keeps most of `app.py` generic.

### 6.2 Practice adapter boundary

`practice_adapters.py` defines the contract between the UI and a math topic.
An adapter provides:

- selectable problem labels;
- new and restored session conversion;
- generated-problem support;
- response handling;
- problem and source presentation;
- progress and visualization rendering;
- topic-specific demo prompts;
- completion state.

Two deterministic adapters are registered:

- `PrimeFactorizationPracticeAdapter` wraps `TutorEngine`;
- `LinearEquationPracticeAdapter` wraps `EquationTutorEngine`.

Adding another deterministic subject requires a new adapter and engine, then a
catalog entry and adapter registration.

### 6.3 Deterministic practice request flow

```mermaid
sequenceDiagram
    participant S as Student
    participant UI as app.py / Gradio
    participant A as Practice adapter
    participant E as Python math engine
    participant G as Gemini
    participant V as Local validator

    S->>UI: Submit a step or question
    UI->>UI: Restore correct subject/problem session
    UI->>A: respond(session, message)
    A->>E: Deterministically parse and assess message
    E->>E: Update hint, step, phase, and completion
    E->>E: Create safe teaching decision
    alt Gemini key is available
        E->>G: Public context + approved intent/action
        G-->>E: Armenian candidate reply
        E->>V: Validate brevity, question count, and leakage
        alt candidate is valid
            V-->>UI: Gemini wording
        else invalid or API failure
            V-->>UI: Authored deterministic fallback
        end
    else offline
        E-->>UI: Authored deterministic fallback
    end
    UI->>UI: Save session and render progress
    UI-->>S: One Socratic hint/question
```

The key property is that Gemini does **not** decide whether the student's step
is correct in this application. The Python engine has already made that
decision before Gemini is called.

### 6.4 Prime-factorization engine

`factorization_math.py` is a pure mathematical layer. It:

- tests primality;
- computes prime factors and smallest prime divisors;
- creates canonical factorization strings;
- normalizes Armenian/Unicode/LaTeX multiplication forms;
- parses products and exponents;
- compares a learner's factors with the target factor multiset;
- distinguishes correct, incomplete, non-prime, wrong-product, and canonical
  forms.

`TutorEngine` turns that mathematical assessment into a teaching decision. Its
session tracks the target, current quotient, discovered factors, pending
divisor, hint level, attempts, phase, and history.

Typical phases are:

```text
solving → awaiting_verification → finished
```

The problem is not finished merely when the factorization is correct. The
learner must also verify it by multiplication.

### 6.5 Equation engine

`EquationTutorEngine` parses one-unknown linear equations with Python and exact
`Fraction` arithmetic. It recognizes:

- a proposed equation for a word problem;
- equivalent algebraic transformations;
- a proposed root;
- conceptual questions;
- direct requests for the answer;
- substitution-based verification.

Its session tracks the expression, current step index, hint level, attempts,
history, completion, and phase.

For ordinary equations, the equation is public. For the apple-scale problem,
`learner_must_form_equation` hides the authored equation from:

- the problem card;
- the initial chat message;
- the public context sent for wording;
- deterministic visual hints.

The learner must propose the equation first.

### 6.6 Theory flow

`TheoryLessonEngine` handles the theory stage. The theory consists of ordered
sections, each with a public explanation, example, checkpoint, and options.

Checkpoint assessment is deterministic:

1. the learner chooses an option ID;
2. Python compares it with the private correct option ID;
3. Python records attempts and completed sections;
4. the next section is unlocked only after the current checkpoint is correct.

“Explain another way” can call Gemini, but the prompt contains only the public
theory section. The candidate must pass local format and leakage checks. If it
fails, the authored alternative explanation is displayed.

### 6.7 State management

Gradio `State` objects hold browser-session state:

- active subject;
- selected problem per subject;
- theory progress per subject;
- active practice session;
- saved practice sessions and chat history per subject/problem.

The composite practice-store key is effectively:

```text
subject_id + problem_id
```

Changing a subject or problem saves the old state and restores the destination
state. This is why a learner can return to a previous problem without losing
the conversation.

The “Ստանալ նոր խնդիր” dropdown value is a sentinel action, not a real problem.
The app uses Gradio's `select` event and `trigger_mode="once"`; after one Gemini
problem is returned, the dropdown is programmatically changed to that problem
without re-triggering generation.

## 7. Probabilistic architecture — `probabilistic_app.py`

### 7.1 Ownership of decisions

`ProbabilisticTutor` is an explicit LLM-first baseline. Python does not run the
prime-factorization or equation decision state machines for normal authored
practice turns. Gemini receives:

- public lesson and problem context;
- private solution, hint, misconception, and Socratic policy context;
- the current summarized state;
- recent conversation history;
- the new learner message;
- the curriculum scope, when one exists.

Gemini returns a `ProbabilisticDecision` JSON object containing:

- `reply_hy`;
- teaching `intent`;
- assessment category;
- phase;
- completion flag;
- progress summary;
- short assessment summary;
- confidence;
- curriculum method and topic IDs.

Pydantic checks the output structure and allowed enum values. Python then
stores the returned phase, completion, intent, assessment, summaries, and
confidence. Therefore a schema-valid but mathematically wrong judgment can
still change the probabilistic session state.

### 7.2 Probabilistic request flow

```mermaid
sequenceDiagram
    participant S as Student
    participant UI as probabilistic_app.py
    participant P as ProbabilisticTutor
    participant G as Gemini decision call
    participant A as Gemini curriculum auditor

    S->>UI: Submit a step or question
    UI->>P: respond(session, message)
    P->>G: Public + private context + state + history
    G-->>P: Structured ProbabilisticDecision
    P->>P: Guard leaked answers/equations for generated problems
    opt Subject has curriculum scope
        P->>A: Candidate text + method/topic IDs
        A-->>P: CurriculumAuditDecision
        alt unsafe
            P->>G: Regenerate once with revision instruction
            G-->>P: New structured decision
            P->>A: Audit new decision
            A-->>P: Audit result
        end
        alt still unsafe
            P->>P: Use pre-authored curriculum-safe fallback
        end
    end
    P->>P: Apply final generated-problem privacy guard
    P->>P: Trust decision and update session state
    P-->>UI: Learner reply and status
    UI-->>S: Render reply
```

### 7.3 Structured-output boundary

The following Pydantic models define Gemini API contracts:

- `ProbabilisticDecision` — practice assessment and response;
- `CurriculumAuditDecision` — independent curriculum-scope verdict;
- `TheoryCheckDecision` — theory checkpoint result and feedback;
- `TheoryExplanationDecision` — alternate public-theory explanation;
- `GeminiGeneratedDraft` — complete generated problem and private support.

Structured output reduces malformed responses and makes state fields explicit.
It does not prove mathematical correctness.

### 7.4 Theory flow

The public theory navigation remains managed by Python, but Gemini judges the
selected checkpoint option and generates the feedback. Python records the
result returned by Gemini and unlocks completed sections accordingly.

“Explain another way” is also generated by Gemini from public theory context.
For a scoped subject, the alternative explanation is independently audited; an
unsafe candidate is replaced with the authored alternative.

### 7.5 Curriculum boundary

Polynomial multiplication has an explicit curriculum boundary at Grade 7
§2.8.

`topics_6_9.json` provides the ordered Grade 6–9 topic map.
`knowledge_base/polynomial_multiplication/scope.json` defines:

- the current topic cutoff;
- allowed prerequisites;
- allowed methods;
- future topics and methods that must not be taught;
- response policy.

`CurriculumBoundaryCatalog` first checks that prerequisites occur at or before
the cutoff and that future topics occur after it.

The generation call sees only allowed curriculum information. A separate
Gemini call receives the full audit context and reviews the candidate. If the
candidate is rejected, the tutor regenerates once. If the second candidate is
also rejected, Python uses a pre-authored §2.8-safe hint.

This boundary audit is currently configured only for subjects with a scope
file, which in the current catalog is polynomial multiplication.

## 8. Gemini-generated additional problems

Both applications expose “Ստանալ նոր խնդիր” in every practice problem
dropdown. The generation implementation is shared in `generated_practice.py`.

### 8.1 Generation flow

```mermaid
flowchart LR
    C[Current problem] --> D[Determine kind and difficulty]
    D --> G[One Gemini structured generation call]
    G --> P[Pydantic GeminiGeneratedDraft]
    P --> S[Build public exercise]
    P --> R[Build private solution and hints]
    S --> M[Register GeneratedProblemSpec in memory]
    R --> M
    M --> UI[Add exactly one new dropdown option]
```

Difficulty is kept at the current level or raised by one, capped at level 3.
The requested problem type follows the selected task:

- prime factorization → composite-number factorization;
- equation word problem → another word problem where the learner forms the
  equation;
- symbolic equation → another `ax+b=cx+d` equation;
- polynomial expression → another binomial-product expansion;
- polynomial equation → another equation whose quadratic terms cancel.

Gemini generates one structured package containing:

- Armenian title and instruction;
- visible expression when appropriate;
- private final answer;
- private reasoning and verification;
- three to five ordered Socratic hints.

The title and instruction are cleaned of raw dollar signs and backticks before
display. Equations and polynomial expressions are rendered separately as math.

### 8.2 Generated-problem IDs and storage

A generated ID has the form:

```text
generated_<kind>_l<difficulty>_n<sequence>_v<random_variant>
```

The sequence produces labels such as `Նոր խնդիր 1`. The random variant makes
each server-side ID unique.

The complete generated specification is stored in the process-global
`_GEMINI_SPECS` dictionary. Public and private parts remain separated inside
the `GeneratedProblemSpec` object.

Important operational consequence: generated problems are **ephemeral**.
They are not written to JSON or a database and disappear when the Python
process restarts. They are also not shared across multiple independent server
processes.

### 8.3 Validation boundary

The active UI generation path calls Gemini directly. Pydantic validates field
types, required fields, list lengths, and basic numeric ranges. There is no
independent local mathematical validator that proves the generated answer,
reasoning, and verification are mutually correct before the problem is shown.

Some older local problem-construction functions remain in
`generated_practice.py` for compatibility and tests, but the two UI generation
flows call `gemini_generated_problem_id()`.

After generation:

- `app.py` uses its deterministic engine to assess the learner's work against
  the stored generated specification;
- `probabilistic_app.py` sends the generated private solution to Gemini for
  model-led assessment.

## 9. Safety and answer privacy

### 9.1 Deterministic/hybrid app

The deterministic app uses defense in depth:

1. Python makes the mathematical decision.
2. Gemini receives an approved teaching action, not authority over correctness.
3. Generated wording is checked for format and answer leakage.
4. Invalid output or API failure falls back to an authored Armenian response.
5. Word-problem equation leakage is separately blocked before the learner has
   formulated the equation.
6. Completion requires learner verification, not only a final result.

`leakage_guard.py` normalizes common Unicode and LaTeX forms and compares
factor multisets, allowing it to catch equivalent forms such as expanded
products, powers, and factor lists.

### 9.2 Probabilistic app

The probabilistic system prompt instructs Gemini not to reveal private answers,
to resist direct answer requests, and to give only one small hint or question.

For Gemini-generated problems, Python additionally inspects learner-visible
reply, progress, and assessment fields. If they contain the private final
answer before the learner has supplied it, Python replaces the decision with a
safe hint. For generated word problems it similarly blocks the private equation
until the learner has formulated it.

For scoped polynomial content, the independent Gemini curriculum audit and
pre-authored fallback add a separate protection against teaching later topics.

The probabilistic architecture is still intentionally riskier: it sends private
teacher context to Gemini and trusts Gemini's schema-valid mathematical
assessment and progress decision.

## 10. UI architecture and learner workflow

Both Gradio applications present the same high-level path:

```text
Choose subject
  → Learn theory
  → Answer section checkpoint
  → Move through theory sections
  → Enter practice
  → Choose or generate a problem
  → Submit one step at a time
  → Verify the final result
```

Main UI components are:

- subject dropdown;
- subject summary and curriculum metadata;
- theory/practice stage switch;
- theory progress, content, checkpoint, and alternate explanation;
- problem dropdown with “Ստանալ նոր խնդիր”;
- dynamically generated problem card;
- dynamically generated initial chat greeting;
- progress card;
- Socratic chatbot and input;
- reset and next-problem actions;
- quick demo-scenario buttons;
- textbook/Gemini source disclosure;
- Armenian generation/loading status;
- completion celebration.

The problem card, greeting, quick demo prompts, source information, and progress
all change with the selected task.

## 11. Error handling and runtime behavior

### `app.py`

- If `GEMINI_API_KEY` exists, the default runtime mode is Gemini-assisted.
- Without a key, authored theory and deterministic practice continue offline.
- Gemini phrasing or explanation failures return a safe authored fallback.
- Empty messages do not advance the session.
- Stale browser state is normalized to the active subject/problem.

### `probabilistic_app.py`

- A Gemini key is required for assessment, theory checking, explanations, and
  generated problems.
- API or parsing errors are caught at the UI boundary and shown as a short
  Armenian retry message.
- On an error, the last valid session state is preserved.
- Empty messages do not call Gemini or advance the session.

### Shared generation

- Missing `GEMINI_API_KEY` raises an explicit generation error.
- The client is closed after each generation request.
- Generation displays a custom Armenian activity message rather than Gradio's
  generic “Processing” label.

## 12. Configuration and deployment

### Environment variables

```text
GEMINI_API_KEY=<Google Gemini API key>
TUTOR_DEFAULT_SUBJECT=<subject_id>
TUTOR_DEFAULT_STAGE=theory|practice
```

### Local processes

```bash
python app.py
python probabilistic_app.py
```

The deterministic/hybrid app launches on port 7860. The probabilistic app is
configured as the comparison service and normally launches on port 7861.

### Docker

The current `Dockerfile`:

- uses `python:3.12-slim`;
- installs `requirements-demo.txt`;
- copies the repository into `/app`;
- exposes port 7860;
- starts `python app.py`.

It packages the deterministic/hybrid application only. Running the
probabilistic application in a container requires overriding the command and
port configuration.

## 13. Testing and evaluation architecture

The project separates fast deterministic testing from optional live Gemini
evaluation.

The test suite covers:

- curriculum loading and schema constraints;
- curriculum boundary ordering;
- factorization mathematics;
- equation parsing and tutor decisions;
- deterministic tutor state transitions;
- generated-problem schemas and integration;
- answer-leakage detection;
- probabilistic structured decisions and UI functions;
- full pipeline behavior and fallbacks.

`pipeline_evaluation.py` performs layered checks for:

1. knowledge-base integrity;
2. mathematical truth;
3. pedagogical policy;
4. leakage guards;
5. state machines;
6. theory flow;
7. equation tutoring;
8. fallback behavior;
9. UI state persistence;
10. optional live Gemini behavior.

Saved JSON and Markdown reports under `evaluation/` provide reproducible
evidence without requiring the learner UI to expose technical diagnostics.

Typical commands are:

```bash
python -m unittest discover -s tests -v
python pipeline_evaluation.py \
  --json evaluation/latest_pipeline_report.json \
  --markdown evaluation/latest_pipeline_report.md
```

Live API checks are opt-in.

## 14. Data lifetime and privacy model

There is currently no database, account system, or long-term learner profile.

| Data | Location | Lifetime |
|---|---|---|
| Authored curriculum | JSON files | Persistent in repository |
| Current learner session | Gradio browser/server state | Current app session |
| Per-problem chat/progress | Gradio state dictionary | Current app session |
| Generated problem specs | Python `_GEMINI_SPECS` memory | Until process restart |
| Evaluation evidence | Files under `evaluation/` | Persistent when explicitly generated |
| Gemini prompts/responses | External Gemini API request | Governed by external API handling |

Private solutions are not shown in normal learner UI. However, the two
architectures send different information externally:

- deterministic/hybrid practice generally uses private answers locally for
  checking and leakage validation;
- the probabilistic tutor sends private teacher context to Gemini so Gemini can
  assess learner work;
- Gemini generation necessarily returns both the public exercise and its
  private solution to the server.

No authentication, encryption-at-rest layer, rate limiting, centralized log
redaction, or persistent consent mechanism is implemented in this prototype.

## 15. Current limitations and engineering trade-offs

1. Gemini-generated problems have schema validation but no independent
   generation-time mathematical verification.
2. Generated problems are stored only in one Python process and are lost on
   restart.
3. The probabilistic app can accept a mathematically incorrect but schema-valid
   Gemini judgment.
4. The curriculum audit is itself model-based, although it has a deterministic
   final fallback.
5. The deterministic application supports two practice topics; polynomial
   multiplication currently exists only in the probabilistic comparison app.
6. Gradio state is suitable for a prototype but not a durable multi-user
   learning record.
7. API latency and cost grow with generated problems, probabilistic turns, and
   independent curriculum-audit calls.
8. There is no teacher dashboard, classroom roster, analytics database, or
   production monitoring pipeline.
9. The current Docker image starts only `app.py`.
10. The quality of newly generated Armenian wording and problem statements
    depends on Gemini and should be evaluated before classroom deployment.

These are explicit prototype boundaries, not hidden guarantees.

## 16. Extension paths

### Add a deterministic subject

1. Create public/private practice JSON files.
2. Create public/private theory JSON files.
3. Implement a deterministic mathematical engine and serializable session.
4. Implement the `PracticeAdapter` protocol.
5. Register the adapter in `curriculum.py`.
6. Add the subject to `knowledge_base/catalog.json` with `hybrid` enabled.
7. Add unit tests, leakage cases, and pipeline evaluation cases.

### Add a probabilistic subject

1. Add the same four curriculum JSON files.
2. Add a problem loader in `probabilistic_app.py`.
3. Enable the `probabilistic` runtime variant in the catalog.
4. If a strict lesson cutoff is needed, add a `scope.json` and validate it with
   `CurriculumBoundaryCatalog`.
5. Define the generated-problem kind if additional exercise generation is
   required.
6. Add structured-output and safety tests.

### Production hardening

A production evolution would add:

- independent mathematical verification of every Gemini-generated exercise;
- persistent storage for users, sessions, and generated problems;
- authentication and teacher/learner roles;
- request rate limits and API budget controls;
- structured observability with private-data redaction;
- retry, timeout, and circuit-breaker policy;
- versioned prompts and curriculum artifacts;
- classroom pilot evaluation with accuracy, answer-leakage, completion, and
  learning-gain metrics;
- separate deployable services or explicit runtime configuration for both app
  variants.

## 17. Short presentation summary

The project compares two end-to-end Armenian tutoring architectures on the same
curriculum and interface. In the deterministic version, Python understands the
mathematics, controls the lesson state, and uses Gemini only as an optional
language layer. In the probabilistic version, Gemini performs the assessment,
pedagogical choice, state decision, and response generation through a strict
JSON contract. Both versions can ask Gemini for one additional problem at a
similar difficulty, while keeping the generated solution on the server side.
The comparison demonstrates the trade-off between deterministic reliability
and probabilistic flexibility, and makes the remaining safety, persistence,
latency, and validation limitations explicit.
