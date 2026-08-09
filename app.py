"""Local Gradio demo for the Armenian Socratic mathematics tutor."""

from __future__ import annotations

import html
import os

import gradio as gr

from curriculum import (
    CurriculumCatalog,
    TheoryLessonEngine,
    TheorySession,
    build_practice_adapter,
)
from generated_practice import (
    GENERATE_PROBLEM_ID,
    GENERATE_PROBLEM_LABEL,
    generated_sequence,
)


catalog = CurriculumCatalog()
SUBJECTS = {subject.subject_id: subject for subject in catalog.subjects()}
requested_subject_id = os.getenv("TUTOR_DEFAULT_SUBJECT", catalog.default_subject_id)
SUBJECT_ID = (
    requested_subject_id
    if requested_subject_id in SUBJECTS
    else catalog.default_subject_id
)
SUBJECT = SUBJECTS[SUBJECT_ID]
PRACTICE_ADAPTERS = {
    subject_id: build_practice_adapter(subject, use_llm=True)
    for subject_id, subject in SUBJECTS.items()
}
THEORY_ENGINES = {
    subject_id: TheoryLessonEngine(catalog, subject_id, use_llm=True)
    for subject_id in SUBJECTS
}
practice_adapter = PRACTICE_ADAPTERS[SUBJECT_ID]
engine = practice_adapter.engine
theory_engine = THEORY_ENGINES[SUBJECT_ID]
EXERCISE_ID = practice_adapter.exercise_id
DEFAULT_ITEM_LABEL = practice_adapter.default_item_label
EXERCISE = getattr(practice_adapter, "exercise", {})
EXERCISE_ITEMS = practice_adapter.items
ITEM_LABELS = practice_adapter.item_labels
ITEM_BY_LABEL = {str(item["label"]): item for item in EXERCISE_ITEMS}
SELECTOR_CHOICES = [
    *practice_adapter.selector_choices(),
    (GENERATE_PROBLEM_LABEL, GENERATE_PROBLEM_ID),
]
SUBJECT_CHOICES = [
    (f"{subject.title_hy} · {subject.grade}-րդ դասարան", subject.subject_id)
    for subject in SUBJECTS.values()
]
DEFAULT_RUNTIME_MODE = "gemini" if os.getenv("GEMINI_API_KEY") else "offline"
LEARNING_STAGES = [
    ("1 · Սովորել տեսությունը", "theory"),
    ("2 · Լուծել վարժություններ", "practice"),
]
requested_stage = os.getenv("TUTOR_DEFAULT_STAGE", "theory")
DEFAULT_LEARNING_STAGE = (
    requested_stage
    if requested_stage in {"theory", "practice"}
    else "theory"
)

APP_CSS = """
:root {
    --tutor-indigo: #4f46e5;
    --tutor-violet: #7c3aed;
    --tutor-cyan: #0891b2;
    --tutor-green: #059669;
    --tutor-amber: #d97706;
}
.gradio-container {
    max-width: 1180px !important;
    margin: 0 auto !important;
    background:
        radial-gradient(circle at 5% 0%, rgba(124, 58, 237, .10), transparent 30%),
        radial-gradient(circle at 95% 12%, rgba(8, 145, 178, .10), transparent 28%);
}
.tutor-hero {
    border: 1px solid rgba(99, 102, 241, .22);
    border-radius: 22px;
    padding: 22px 26px;
    margin: 4px 0 18px;
    color: white;
    background: linear-gradient(115deg, #312e81 0%, #5b21b6 48%, #0e7490 100%);
    box-shadow: 0 18px 45px rgba(49, 46, 129, .20);
    overflow: hidden;
    position: relative;
}
.tutor-hero::after {
    content: "";
    position: absolute;
    width: 180px;
    height: 180px;
    border-radius: 50%;
    right: -55px;
    top: -95px;
    border: 30px solid rgba(255, 255, 255, .08);
}
.tutor-hero h1 {
    margin: 0 0 7px;
    font-size: clamp(1.55rem, 3vw, 2.35rem);
    color: white !important;
}
.tutor-hero p {
    margin: 0;
    opacity: .88;
    font-size: 1.02rem;
    color: white !important;
}
#tutor-chat {
    min-height: 330px !important;
}
.progress-card {
    border: 1px solid rgba(99, 102, 241, .20) !important;
    border-radius: 16px !important;
    padding: 12px 16px !important;
    background: linear-gradient(145deg, rgba(99, 102, 241, .07), rgba(8, 145, 178, .05)) !important;
}
.visual-card {
    border: 1px solid rgba(99, 102, 241, .18);
    border-radius: 18px;
    padding: 16px 18px;
    background: var(--background-fill-primary);
    box-shadow: 0 10px 28px rgba(15, 23, 42, .06);
    margin-bottom: 12px;
}
.visual-title {
    font-size: .8rem;
    text-transform: uppercase;
    letter-spacing: .08em;
    font-weight: 800;
    opacity: .68;
    margin-bottom: 12px;
}
.factor-path {
    display: flex;
    align-items: center;
    gap: 9px;
    flex-wrap: wrap;
    min-height: 56px;
}
.factor-node {
    width: 50px;
    height: 50px;
    display: grid;
    place-items: center;
    border-radius: 15px;
    color: #312e81;
    background: linear-gradient(145deg, #eef2ff, #e0e7ff);
    border: 2px solid #a5b4fc;
    font-size: 1.05rem;
    font-weight: 900;
    animation: node-pop .42s cubic-bezier(.2,.8,.2,1) both;
}
.factor-node.current {
    color: #0e7490;
    border-color: #22d3ee;
    background: #ecfeff;
    animation: node-pop .42s ease both, node-pulse 1.8s ease-in-out infinite 1s;
}
.factor-node.done {
    color: #047857;
    border-color: #34d399;
    background: #ecfdf5;
}
.factor-op {
    display: grid;
    place-items: center;
    min-width: 42px;
    color: var(--tutor-violet);
    font-weight: 900;
    font-size: .84rem;
    animation: slide-in .35s ease both;
}
.factor-op::after {
    content: "→";
    display: block;
    font-size: 1.1rem;
    line-height: .7;
}
.factor-empty {
    color: var(--body-text-color-subdued);
    font-size: .92rem;
}
.celebration {
    position: relative;
    overflow: hidden;
    min-height: 94px;
    display: grid;
    place-items: center;
    text-align: center;
    border-radius: 18px;
    color: white;
    background: linear-gradient(120deg, #047857, #0e7490, #5b21b6);
    box-shadow: 0 15px 35px rgba(5, 150, 105, .18);
    animation: celebration-in .55s cubic-bezier(.2,.9,.2,1) both;
}
.celebration strong { display: block; font-size: 1.25rem; }
.celebration small { opacity: .86; }
.confetti {
    position: absolute;
    top: -18px;
    width: 9px;
    height: 18px;
    border-radius: 3px;
    animation: confetti-fall 2.8s linear infinite;
}
.confetti:nth-child(1) { left: 8%; background:#fde047; animation-delay:.1s; }
.confetti:nth-child(2) { left: 22%; background:#f472b6; animation-delay:.8s; }
.confetti:nth-child(3) { left: 39%; background:#67e8f9; animation-delay:.4s; }
.confetti:nth-child(4) { left: 58%; background:#c4b5fd; animation-delay:1.2s; }
.confetti:nth-child(5) { left: 75%; background:#fb923c; animation-delay:.2s; }
.confetti:nth-child(6) { left: 91%; background:#86efac; animation-delay:1s; }
.demo-prompts button { font-size: .82rem !important; }
.learning-stage {
    max-width: 650px;
    margin: 0 auto 12px;
}
.theory-shell {
    border-radius: 20px;
    padding: 20px;
    border: 1px solid rgba(124, 58, 237, .20);
    background: linear-gradient(145deg, rgba(124, 58, 237, .06), rgba(8, 145, 178, .04));
    box-shadow: 0 14px 38px rgba(30, 41, 59, .07);
}
.theory-progress-track {
    display: grid;
    gap: 7px;
    margin: 10px 0 18px;
}
.theory-progress-step {
    height: 7px;
    border-radius: 999px;
    background: rgba(100, 116, 139, .16);
}
.theory-progress-step.current { background: var(--tutor-violet); }
.theory-progress-step.complete { background: var(--tutor-green); }
.theory-card {
    border-radius: 18px;
    padding: 20px 22px;
    background: var(--background-fill-primary);
    border: 1px solid rgba(99, 102, 241, .16);
}
.theory-card h2 { margin: 5px 0 13px; font-size: 1.45rem; }
.theory-card p { line-height: 1.65; margin: 8px 0; }
.theory-step-label {
    display: inline-flex;
    padding: 4px 9px;
    border-radius: 999px;
    color: #5b21b6;
    background: #ede9fe;
    font-size: .75rem;
    font-weight: 900;
    letter-spacing: .04em;
}
.theory-example {
    margin-top: 14px;
    padding: 13px 15px;
    border-left: 4px solid var(--tutor-cyan);
    border-radius: 4px 12px 12px 4px;
    background: rgba(6, 182, 212, .07);
}
.theory-key-point {
    margin-top: 13px;
    padding: 11px 14px;
    border-radius: 12px;
    background: rgba(245, 158, 11, .09);
    border: 1px solid rgba(217, 119, 6, .18);
    font-weight: 700;
}
.theory-feedback {
    padding: 11px 13px;
    border-radius: 12px;
    margin-top: 8px;
    border: 1px solid rgba(100, 116, 139, .18);
}
.theory-feedback.correct {
    background: rgba(16, 185, 129, .09);
    border-color: rgba(5, 150, 105, .30);
}
.theory-feedback.retry {
    background: rgba(245, 158, 11, .09);
    border-color: rgba(217, 119, 6, .28);
}
.theory-complete {
    padding: 16px 18px;
    border-radius: 16px;
    color: white;
    background: linear-gradient(110deg, #047857, #0e7490);
    box-shadow: 0 12px 30px rgba(5, 150, 105, .18);
}
.subject-picker {
    margin-bottom: 8px;
}
.subject-summary {
    padding: 10px 14px;
    border-radius: 13px;
    border: 1px solid rgba(8, 145, 178, .18);
    background: rgba(8, 145, 178, .05);
    margin-bottom: 10px;
}
.equation-path {
    display: flex;
    align-items: stretch;
    gap: 9px;
    flex-wrap: wrap;
}
.equation-step {
    min-width: 150px;
    display: flex;
    flex-direction: column;
    gap: 4px;
    padding: 11px 13px;
    border-radius: 13px;
    border: 2px solid rgba(99, 102, 241, .20);
    background: rgba(238, 242, 255, .72);
    position: relative;
}
.equation-step:not(:last-child)::after {
    content: "→";
    position: absolute;
    right: -18px;
    top: 50%;
    color: var(--tutor-violet);
    font-weight: 900;
}
.equation-step small { opacity: .62; }
.equation-step strong { font-size: 1rem; color: #312e81; }
.equation-step.current { border-color: #22d3ee; background: #ecfeff; }
.equation-step.done { border-color: #34d399; background: #ecfdf5; }
@keyframes node-pop {
    from { opacity: 0; transform: scale(.7) translateY(8px); }
    to { opacity: 1; transform: scale(1) translateY(0); }
}
@keyframes node-pulse {
    50% { box-shadow: 0 0 0 7px rgba(34, 211, 238, .12); }
}
@keyframes slide-in {
    from { opacity: 0; transform: translateX(-7px); }
    to { opacity: 1; transform: translateX(0); }
}
@keyframes celebration-in {
    from { opacity: 0; transform: scale(.94); }
    to { opacity: 1; transform: scale(1); }
}
@keyframes confetti-fall {
    0% { transform: translateY(-15px) rotate(0deg); }
    100% { transform: translateY(135px) rotate(520deg); }
}
@media (max-width: 760px) {
    .tutor-hero { padding: 18px; }
}
"""


def _normalize_subject_id(subject_id: str | None) -> str:
    value = str(subject_id or SUBJECT_ID)
    return value if value in SUBJECTS else SUBJECT_ID


def _subject(subject_id: str | None = None):
    return SUBJECTS[_normalize_subject_id(subject_id)]


def _practice(subject_id: str | None = None):
    return PRACTICE_ADAPTERS[_normalize_subject_id(subject_id)]


def _theory(subject_id: str | None = None):
    return THEORY_ENGINES[_normalize_subject_id(subject_id)]


def _subject_summary_html(subject_id: str | None = None) -> str:
    definition = _subject(subject_id)
    adapter = _practice(subject_id)
    return (
        '<div class="subject-summary">'
        f'<strong>{html.escape(definition.title_hy)}</strong> · '
        f'{definition.grade}-րդ դասարան<br>'
        f'<small>{html.escape(definition.description_hy)} · '
        f'{len(adapter.item_labels)} գործնական խնդիր</small></div>'
    )


def _target(item_label: str) -> int:
    return practice_adapter.target(item_label)


def _fresh_session(
    item_label: str = DEFAULT_ITEM_LABEL,
    subject_id: str | None = None,
):
    return _practice(subject_id).new_session(item_label)


def _initial_message(item_label: str, subject_id: str | None = None) -> str:
    return _practice(subject_id).initial_message(item_label)


def _initial_history(item_label: str, subject_id: str | None = None):
    return [
        {
            "role": "assistant",
            "content": _initial_message(item_label, subject_id),
        }
    ]


def _history_for_problem(
    history,
    item_label: str,
    subject_id: str | None = None,
):
    """Keep chat history only when its generated opener belongs to this task."""

    expected = _initial_history(item_label, subject_id)
    candidate = list(history or [])
    if not candidate:
        return expected

    first = candidate[0]
    if not isinstance(first, dict) or first.get("role") != "assistant":
        return candidate

    content = str(first.get("content", ""))
    generated_opener = content.startswith(("Սկսենք ", "Ես քեզ կօգնեմ "))
    if generated_opener and content != expected[0]["content"]:
        return expected
    return candidate


def _problem_markdown(item_label: str, subject_id: str | None = None) -> str:
    return _practice(subject_id).problem_markdown(item_label)


def _source_markdown(item_label: str, subject_id: str | None = None) -> str:
    return _practice(subject_id).source_markdown(item_label)


def _progress_markdown(session, subject_id: str | None = None) -> str:
    return _practice(subject_id).progress_markdown(session)


def _factor_path_html(session, subject_id: str | None = None) -> str:
    return _practice(subject_id).visualization_html(session)


def _brain_html(reply=None, *, restored: bool = False) -> str:
    """Backward-compatible hidden callback value for the removed debug panel."""

    return ""


def _celebration_html(session, subject_id: str | None = None) -> str:
    return _practice(subject_id).celebration_html(session)


def _theory_session(value=None, subject_id: str | None = None) -> TheorySession:
    selected_subject_id = _normalize_subject_id(
        subject_id or (value or {}).get("subject_id")
    )
    selected_engine = _theory(selected_subject_id)
    if value:
        try:
            session = TheorySession.from_dict(value)
            if session.subject_id == selected_subject_id:
                selected_engine.section(session)
                return session
        except (KeyError, TypeError, ValueError):
            pass
    return selected_engine.new_session()


def _theory_progress_html(session: TheorySession) -> str:
    selected_engine = _theory(session.subject_id)
    definition = _subject(session.subject_id)
    section = selected_engine.section(session)
    pieces = []
    for index, candidate in enumerate(selected_engine.sections):
        if candidate["section_id"] in session.completed_sections:
            state = "complete"
        elif index == session.section_index:
            state = "current"
        else:
            state = ""
        pieces.append(f'<i class="theory-progress-step {state}"></i>')
    return f"""
<div class="theory-shell">
  <div class="visual-title">Ուսուցման ուղի · {html.escape(definition.title_hy)}</div>
  <strong>Քայլ {session.section_index + 1}/{selected_engine.section_count} · {html.escape(section['title_hy'])}</strong>
  <div class="theory-progress-track" style="grid-template-columns:repeat({selected_engine.section_count},minmax(0,1fr))">{''.join(pieces)}</div>
  <div class="factor-empty">Ավարտված բաժիններ՝ {len(session.completed_sections)}/{selected_engine.section_count}</div>
</div>
"""


def _theory_section_html(session: TheorySession) -> str:
    section = _theory(session.subject_id).section(session)
    paragraphs = "".join(
        f"<p>{html.escape(str(paragraph))}</p>"
        for paragraph in section["explanation_hy"]
    )
    return f"""
<div class="theory-card">
  <span class="theory-step-label">{html.escape(section['step_label_hy'])}</span>
  <h2>{html.escape(section['title_hy'])}</h2>
  {paragraphs}
  <div class="theory-example"><strong>Օրինակ</strong><br>{html.escape(section['example_hy'])}</div>
  <div class="theory-key-point">💡 {html.escape(section['key_point_hy'])}</div>
</div>
"""


def _theory_question_markdown(session: TheorySession) -> str:
    checkpoint = _theory(session.subject_id).section(session)["checkpoint"]
    return f"### Ստուգիր քեզ\n\n{checkpoint['question_hy']}"


def _theory_option_choices(session: TheorySession) -> list[tuple[str, str]]:
    checkpoint = _theory(session.subject_id).section(session)["checkpoint"]
    return [
        (str(option["label_hy"]), str(option["option_id"]))
        for option in checkpoint["options"]
    ]


def _theory_completion_html(session: TheorySession) -> str:
    if not session.complete:
        return ""
    selected_engine = _theory(session.subject_id)
    completion = str(
        selected_engine.lesson.get(
            "completion_hy",
            "Դու ավարտեցիր թեմայի տեսական ուղին և պատրաստ ես անցնել վարժություններին։",
        )
    )
    return """
<div class="theory-complete">
  <strong>Տեսական մասը ավարտված է ✓</strong><br>
  %s
</div>
""" % html.escape(completion)


def _theory_view_updates(
    session: TheorySession,
    *,
    feedback: str = "",
    feedback_correct: bool | None = None,
    selected_option: str | None = None,
    alternate: str = "",
):
    selected_engine = _theory(session.subject_id)
    section = selected_engine.section(session)
    section_complete = section["section_id"] in session.completed_sections
    if feedback:
        feedback_class = "correct" if feedback_correct else "retry"
        feedback_html = (
            f'<div class="theory-feedback {feedback_class}">{html.escape(feedback)}</div>'
        )
    else:
        feedback_html = ""
    if session.section_index == selected_engine.section_count - 1:
        next_label = "Տեսական բաժիններն ավարտված են ✓"
    else:
        next_label = "Հաջորդ բաժինը →"
    return (
        _theory_section_html(session),
        _theory_question_markdown(session),
        gr.update(
            choices=_theory_option_choices(session),
            value=selected_option,
            interactive=not section_complete,
        ),
        feedback_html,
        _theory_progress_html(session),
        gr.update(interactive=session.section_index > 0),
        gr.update(
            interactive=(
                section_complete
                and session.section_index < selected_engine.section_count - 1
            ),
            value=next_label,
        ),
        gr.update(visible=session.complete, interactive=session.complete),
        session.to_dict(),
        alternate,
        gr.update(interactive=not section_complete),
        _theory_completion_html(session),
    )


def check_theory_answer(selected_option, session_value):
    session = _theory_session(session_value)
    result = _theory(session.subject_id).check_checkpoint(session, selected_option)
    return _theory_view_updates(
        session,
        feedback=result.text,
        feedback_correct=result.correct,
        selected_option=selected_option,
    )


def next_theory_section(session_value):
    session = _theory_session(session_value)
    selected_engine = _theory(session.subject_id)
    moved = selected_engine.next_section(session)
    if moved:
        return _theory_view_updates(session)
    section = selected_engine.section(session)
    if section["section_id"] not in session.completed_sections:
        return _theory_view_updates(
            session,
            feedback="Նախ պատասխանիր ստուգիչ հարցին, ապա բացիր հաջորդ բաժինը։",
            feedback_correct=False,
        )
    return _theory_view_updates(session)


def previous_theory_section(session_value):
    session = _theory_session(session_value)
    _theory(session.subject_id).previous_section(session)
    return _theory_view_updates(session)


def explain_theory_again(session_value, runtime_mode):
    session = _theory_session(session_value)
    explanation = _theory(session.subject_id).explain_again(
        session,
        use_llm=runtime_mode == "gemini",
    )
    source = "Gemini" if explanation.source == "gemini" else "անվտանգ հեղինակային բացատրություն"
    return (
        '<div class="theory-example"><strong>Մեկ այլ ձևով</strong><br>'
        f'{html.escape(explanation.text)}<br><small>Աղբյուր՝ {source}</small></div>'
    )


def switch_learning_stage(stage, session_value=None):
    stage = stage if stage in {"theory", "practice"} else "theory"
    return (
        gr.update(value=stage),
        gr.update(visible=stage == "theory"),
        gr.update(visible=stage == "practice"),
        "",
    )


def begin_practice(session_value):
    return (
        gr.update(value="practice"),
        gr.update(visible=False),
        gr.update(visible=True),
        "",
    )


def _selector_choices(
    store: dict,
    subject_id: str | None = None,
) -> list[tuple[str, str]]:
    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    visible_labels = list(adapter.item_labels)
    for entry in store.values():
        state = entry.get("session", {}) if isinstance(entry, dict) else {}
        try:
            stored_session = adapter.session_from_dict(state)
            stored_label = adapter.session_item_label(stored_session)
        except (KeyError, TypeError, ValueError):
            continue
        if (
            adapter.is_generated_item(stored_label)
            and adapter.supports_item(stored_label)
            and stored_label not in visible_labels
        ):
            visible_labels.append(stored_label)
    visible_labels.sort(
        key=lambda label: (
            1 if adapter.is_generated_item(label) else 0,
            generated_sequence(label) or adapter.item_labels.index(label) + 1,
        )
    )

    choices = []
    for label in visible_labels:
        entry = store.get(_problem_store_key(label, selected_subject_id), {})
        state = entry.get("session", {}) if isinstance(entry, dict) else {}
        try:
            stored_session = adapter.session_from_dict(state)
        except (KeyError, TypeError, ValueError):
            stored_session = None
        if stored_session is not None and adapter.is_finished(stored_session):
            marker = "✓ "
        elif stored_session is not None and adapter.has_progress(stored_session):
            marker = "● "
        else:
            marker = ""
        choices.append((f"{marker}{adapter.selector_label(label)}", label))
    choices.append((GENERATE_PROBLEM_LABEL, GENERATE_PROBLEM_ID))
    return choices


def _selector_update(
    store: dict,
    item_label: str,
    subject_id: str | None = None,
):
    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    normalized_label = (
        item_label
        if adapter.supports_item(item_label)
        else adapter.default_item_label
    )
    return gr.update(
        choices=_selector_choices(store, selected_subject_id),
        value=normalized_label,
    )


def _status_markdown(reply=None) -> str:
    if reply is None:
        return "**Կարգավիճակ:** պատրաստ · **Հուշման մակարդակ:** 0"
    safety = "արգելափակվեց արտահոսք" if reply.leakage_blocked else "անվտանգ"
    phase_labels = {
        "solving": "լուծում",
        "awaiting_verification": "ստուգում",
        "finished": "ավարտված",
    }
    return (
        f"**Աղբյուր:** `{reply.source}` · "
        f"**Մտադրություն:** `{reply.intent}` · "
        f"**Փուլ:** {phase_labels.get(reply.phase, reply.phase)} · "
        f"**Հուշման մակարդակ:** {reply.hint_level} · "
        f"**Անվտանգություն:** {safety}"
    )


def _new_problem_entry(
    item_label: str,
    subject_id: str | None = None,
) -> dict:
    """Create the browser-local state kept for one exercise item."""

    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    session = adapter.new_session(item_label)
    return {
        "session": adapter.session_to_dict(session),
        "history": _initial_history(item_label, selected_subject_id),
        "status": _status_markdown(),
    }


def _problem_store_key(
    item_label: str,
    subject_id: str | None = None,
) -> str:
    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    return f"{selected_subject_id}:{adapter.exercise_id}:{item_label}"


def _problem_store(problem_store_value) -> dict:
    """Return a shallow copy so Gradio observes state updates reliably."""

    return dict(problem_store_value or {})


def _save_problem(
    store: dict,
    session_value,
    history,
    *,
    status: str | None = None,
    subject_id: str | None = None,
) -> dict:
    """Save the active problem without sharing its mutable chat list."""

    if not session_value:
        return store
    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    try:
        session = adapter.session_from_dict(session_value)
    except (KeyError, TypeError, ValueError):
        return store
    item_label = adapter.session_item_label(session)
    if not adapter.supports_item(item_label):
        return store

    key = _problem_store_key(item_label, selected_subject_id)
    previous = store.get(key, {})
    updated = dict(store)
    updated[key] = {
        "session": adapter.session_to_dict(session),
        "history": _history_for_problem(
            history,
            item_label,
            selected_subject_id,
        ),
        "status": status or previous.get("status") or _status_markdown(),
    }
    return updated


def _restore_problem(
    item_label: str,
    store: dict,
    subject_id: str | None = None,
):
    """Restore a visited problem, or initialize it on its first visit."""

    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    label = item_label if adapter.supports_item(item_label) else adapter.default_item_label
    key = _problem_store_key(label, selected_subject_id)
    entry = store.get(key)
    if entry:
        try:
            session = adapter.session_from_dict(entry["session"])
            if adapter.session_matches(session, label):
                # A fresh exercise must always open with its own task-specific
                # greeting. Never let a stale browser event attach the previous
                # exercise's opener to an untouched session.
                restored_history = (
                    _history_for_problem(
                        entry.get("history"),
                        label,
                        selected_subject_id,
                    )
                    if adapter.has_progress(session)
                    else _initial_history(label, selected_subject_id)
                )
                return (
                    session,
                    restored_history,
                    entry.get("status") or _status_markdown(),
                    store,
                )
        except (KeyError, TypeError, ValueError):
            pass

    entry = _new_problem_entry(label, selected_subject_id)
    updated = dict(store)
    updated[key] = entry
    return (
        adapter.session_from_dict(entry["session"]),
        list(entry["history"]),
        entry["status"],
        updated,
    )


def submit_message(
    message,
    history,
    session_value,
    selected_item_label,
    problem_store_value=None,
    runtime_mode=None,
    subject_id=None,
):
    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    message = str(message or "").strip()
    selected_item_label = (
        selected_item_label
        if adapter.supports_item(selected_item_label)
        else adapter.default_item_label
    )
    store = _problem_store(problem_store_value)
    try:
        session = (
            adapter.session_from_dict(session_value)
            if session_value
            else adapter.new_session(selected_item_label)
        )
    except (KeyError, TypeError, ValueError):
        session, history, _, store = _restore_problem(
            selected_item_label,
            store,
            selected_subject_id,
        )

    # A dropdown event and a chat submit can arrive close together. Never let
    # stale state from the previously selected problem handle the new one.
    if not adapter.session_matches(session, selected_item_label):
        store = _save_problem(
            store,
            adapter.session_to_dict(session),
            history,
            subject_id=selected_subject_id,
        )
        session, history, _, store = _restore_problem(
            selected_item_label,
            store,
            selected_subject_id,
        )
    else:
        history = list(history or [])

    if not message:
        status = store.get(
            _problem_store_key(selected_item_label, selected_subject_id), {}
        ).get(
            "status"
        ) or _status_markdown()
        store = _save_problem(
            store,
            adapter.session_to_dict(session),
            history,
            status=status,
            subject_id=selected_subject_id,
        )
        return (
            "",
            history,
            adapter.session_to_dict(session),
            status,
            _progress_markdown(session, selected_subject_id),
            _factor_path_html(session, selected_subject_id),
            _brain_html(restored=True),
            _celebration_html(session, selected_subject_id),
            store,
            _selector_update(store, selected_item_label, selected_subject_id),
        )

    use_llm = None if runtime_mode is None else runtime_mode == "gemini"
    reply = adapter.respond(session, message, use_llm=use_llm)
    history.extend(
        [
            {"role": "user", "content": message},
            {"role": "assistant", "content": reply.text},
        ]
    )
    status = _status_markdown(reply)
    store = _save_problem(
        store,
        adapter.session_to_dict(session),
        history,
        status=status,
        subject_id=selected_subject_id,
    )
    return (
        "",
        history,
        adapter.session_to_dict(session),
        status,
        _progress_markdown(session, selected_subject_id),
        _factor_path_html(session, selected_subject_id),
        _brain_html(reply),
        _celebration_html(session, selected_subject_id),
        store,
        _selector_update(store, selected_item_label, selected_subject_id),
    )


def change_problem(
    item_label,
    current_session_value=None,
    current_history=None,
    problem_store_value=None,
    subject_id=None,
):
    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    item_label = (
        item_label
        if adapter.supports_item(item_label)
        else adapter.default_item_label
    )
    store = _problem_store(problem_store_value)
    store = _save_problem(
        store,
        current_session_value,
        current_history,
        subject_id=selected_subject_id,
    )
    was_visited = _problem_store_key(item_label, selected_subject_id) in store
    session, history, status, store = _restore_problem(
        item_label,
        store,
        selected_subject_id,
    )
    return (
        _problem_markdown(item_label, selected_subject_id),
        history,
        adapter.session_to_dict(session),
        status,
        _progress_markdown(session, selected_subject_id),
        _source_markdown(item_label, selected_subject_id),
        _factor_path_html(session, selected_subject_id),
        _brain_html(restored=was_visited),
        _celebration_html(session, selected_subject_id),
        store,
    )


def select_or_generate_problem(
    item_label,
    current_session_value=None,
    current_history=None,
    problem_store_value=None,
    subject_id=None,
):
    """Resolve the dropdown action to a validated generated exercise."""

    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    store = _problem_store(problem_store_value)
    if item_label == GENERATE_PROBLEM_ID:
        try:
            current_session = adapter.session_from_dict(current_session_value)
            current_label = adapter.session_item_label(current_session)
            if not adapter.supports_item(current_label):
                current_label = adapter.default_item_label
        except (KeyError, TypeError, ValueError):
            current_label = adapter.default_item_label
        store = _save_problem(
            store,
            current_session_value,
            current_history,
            subject_id=selected_subject_id,
        )
        sequences = [
            generated_sequence(value)
            for _, value in _selector_choices(store, selected_subject_id)
        ]
        sequence = max((value or 0 for value in sequences), default=0) + 1
        item_label = adapter.generate_item(current_label, sequence)
        changed = change_problem(
            item_label,
            None,
            None,
            store,
            selected_subject_id,
        )
    else:
        changed = change_problem(
            item_label,
            current_session_value,
            current_history,
            store,
            selected_subject_id,
        )
    selected_label = (
        item_label
        if adapter.supports_item(item_label)
        else adapter.default_item_label
    )
    return (
        _selector_update(changed[-1], selected_label, selected_subject_id),
        *changed,
    )


def generation_activity(item_label):
    if item_label != GENERATE_PROBLEM_ID:
        return gr.update(value="", visible=False)
    return gr.update(
        value=(
            "> ✨ **Նոր խնդիր եմ ստեղծում…**  \n"
            "> Մի փոքր սպասիր․ պատրաստում եմ պայմանն ու հուշումները։"
        ),
        visible=True,
    )


def clear_generation_activity():
    return gr.update(value="", visible=False)


def reset_problem(item_label, problem_store_value=None, subject_id=None):
    """Explicitly discard only the selected problem's saved progress."""

    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    item_label = (
        item_label
        if adapter.supports_item(item_label)
        else adapter.default_item_label
    )
    store = _problem_store(problem_store_value)
    entry = _new_problem_entry(item_label, selected_subject_id)
    store[_problem_store_key(item_label, selected_subject_id)] = entry
    session = adapter.session_from_dict(entry["session"])
    return (
        _problem_markdown(item_label, selected_subject_id),
        list(entry["history"]),
        adapter.session_to_dict(session),
        entry["status"],
        _progress_markdown(session, selected_subject_id),
        _source_markdown(item_label, selected_subject_id),
        _factor_path_html(session, selected_subject_id),
        _brain_html(),
        _celebration_html(session, selected_subject_id),
        store,
        _selector_update(store, item_label, selected_subject_id),
    )


def next_problem(
    session_value,
    history=None,
    problem_store_value=None,
    subject_id=None,
):
    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    try:
        session = (
            adapter.session_from_dict(session_value)
            if session_value
            else adapter.new_session(adapter.default_item_label)
        )
    except (KeyError, TypeError, ValueError):
        session = adapter.new_session(adapter.default_item_label)
    current = adapter.session_item_label(session) or adapter.default_item_label
    visible_labels = [
        value
        for _, value in _selector_choices(
            _problem_store(problem_store_value),
            selected_subject_id,
        )
        if value != GENERATE_PROBLEM_ID
    ]
    index = visible_labels.index(current) if current in visible_labels else 0
    next_label = visible_labels[(index + 1) % len(visible_labels)]
    changed = change_problem(
        next_label,
        adapter.session_to_dict(session),
        history,
        problem_store_value,
        selected_subject_id,
    )
    return (
        _selector_update(changed[-1], next_label, selected_subject_id),
        *changed,
    )


def _demo_prompts(subject_id: str | None, item_label: str | None):
    return _practice(subject_id).demo_prompts(item_label)


def _demo_intro_markdown(subject_id: str | None, item_label: str | None) -> str:
    adapter = _practice(subject_id)
    label = item_label if adapter.supports_item(item_label) else adapter.default_item_label
    return (
        f"Ընտրված է **{adapter.selector_label(label)}**։ Սեղմիր սցենարը, "
        "ապա՝ **Ուղարկել**։"
    )


def _demo_message(index: int, subject_id: str | None, item_label: str | None) -> str:
    prompts = _demo_prompts(subject_id, item_label)
    return prompts[index][1] if 0 <= index < len(prompts) else ""


def _demo_button_updates(subject_id: str | None, item_label: str | None):
    return tuple(gr.update(value=label) for label, _ in _demo_prompts(subject_id, item_label))


def update_demo_controls(subject_id, item_label):
    return (
        _demo_intro_markdown(subject_id, item_label),
        *_demo_button_updates(subject_id, item_label),
    )


def sync_active_chat(
    subject_id,
    item_label,
    session_value,
    problem_store_value,
):
    """Make the rendered chat correspond to the active task after navigation."""

    selected_subject_id = _normalize_subject_id(subject_id)
    adapter = _practice(selected_subject_id)
    label = item_label if adapter.supports_item(item_label) else adapter.default_item_label
    try:
        session = adapter.session_from_dict(session_value)
    except (KeyError, TypeError, ValueError):
        session = adapter.new_session(label)

    if not adapter.session_matches(session, label) or not adapter.has_progress(session):
        history = _initial_history(label, selected_subject_id)
    else:
        entry = _problem_store(problem_store_value).get(
            _problem_store_key(label, selected_subject_id),
            {},
        )
        history = _history_for_problem(
            entry.get("history") if isinstance(entry, dict) else None,
            label,
            selected_subject_id,
        )
    return gr.update(value=history)


def change_subject(
    new_subject_id,
    active_subject_id,
    current_theory_value,
    theory_store_value,
    current_item_label,
    current_session_value,
    current_history,
    problem_store_value,
    selection_store_value,
):
    """Switch subject runtimes while preserving each subject's local progress."""

    new_subject_id = _normalize_subject_id(new_subject_id)
    old_subject_id = _normalize_subject_id(active_subject_id)

    theory_store = dict(theory_store_value or {})
    current_theory = _theory_session(current_theory_value, old_subject_id)
    theory_store[old_subject_id] = current_theory.to_dict()
    new_theory = _theory_session(
        theory_store.get(new_subject_id),
        new_subject_id,
    )
    theory_store[new_subject_id] = new_theory.to_dict()

    store = _problem_store(problem_store_value)
    store = _save_problem(
        store,
        current_session_value,
        current_history,
        subject_id=old_subject_id,
    )
    selection_store = dict(selection_store_value or {})
    old_adapter = _practice(old_subject_id)
    if old_adapter.supports_item(current_item_label):
        selection_store[old_subject_id] = current_item_label

    new_adapter = _practice(new_subject_id)
    new_item_label = selection_store.get(
        new_subject_id,
        new_adapter.default_item_label,
    )
    if not new_adapter.supports_item(new_item_label):
        new_item_label = new_adapter.default_item_label
    selection_store[new_subject_id] = new_item_label

    was_visited = _problem_store_key(new_item_label, new_subject_id) in store
    session, history, status, store = _restore_problem(
        new_item_label,
        store,
        new_subject_id,
    )
    practice_values = (
        _selector_update(store, new_item_label, new_subject_id),
        _problem_markdown(new_item_label, new_subject_id),
        gr.update(value=history),
        new_adapter.session_to_dict(session),
        status,
        _progress_markdown(session, new_subject_id),
        _source_markdown(new_item_label, new_subject_id),
        _factor_path_html(session, new_subject_id),
        _brain_html(restored=was_visited),
        _celebration_html(session, new_subject_id),
        store,
    )
    return (
        _subject_summary_html(new_subject_id),
        new_subject_id,
        theory_store,
        selection_store,
        *_theory_view_updates(new_theory),
        *practice_values,
        _demo_intro_markdown(new_subject_id, new_item_label),
        *_demo_button_updates(new_subject_id, new_item_label),
    )


initial_session = _fresh_session()
initial_history = _initial_history(DEFAULT_ITEM_LABEL)
initial_problem_store = {
    _problem_store_key(DEFAULT_ITEM_LABEL): {
        "session": practice_adapter.session_to_dict(initial_session),
        "history": initial_history,
        "status": _status_markdown(),
    }
}
initial_theory_session = theory_engine.new_session()
initial_theory_store = {SUBJECT_ID: initial_theory_session.to_dict()}
initial_selection_store = {SUBJECT_ID: DEFAULT_ITEM_LABEL}
initial_demo_prompts = _demo_prompts(SUBJECT_ID, DEFAULT_ITEM_LABEL)

with gr.Blocks(title="Հայերեն Սոկրատյան մաթեմատիկայի ուսուցիչ") as demo:
    gr.HTML(
        """
<div class="tutor-hero">
  <h1>Հայերեն Սոկրատյան մաթեմատիկայի ուսուցիչ</h1>
  <p>Սովորիր գաղափարը, ստուգիր քեզ, ապա լուծիր վարժությունները՝ առանց պատրաստի պատասխանի։</p>
</div>
"""
    )
    subject_selector = gr.Dropdown(
        choices=SUBJECT_CHOICES,
        value=SUBJECT_ID,
        label="Ընտրիր մաթեմատիկայի թեման",
        interactive=True,
        elem_classes="subject-picker",
    )
    subject_summary = gr.HTML(_subject_summary_html(SUBJECT_ID))
    active_subject_state = gr.State(value=SUBJECT_ID)
    theory_store = gr.State(value=initial_theory_store)
    selection_store = gr.State(value=initial_selection_store)
    learning_stage = gr.Radio(
        choices=LEARNING_STAGES,
        value=DEFAULT_LEARNING_STAGE,
        label="Ուսուցման փուլ",
        container=True,
        elem_classes="learning-stage",
    )

    theory_state = gr.State(value=initial_theory_session.to_dict())
    with gr.Column(visible=DEFAULT_LEARNING_STAGE == "theory") as theory_panel:
        theory_progress = gr.HTML(_theory_progress_html(initial_theory_session))
        with gr.Row(equal_height=False):
            with gr.Column(scale=3):
                theory_content = gr.HTML(_theory_section_html(initial_theory_session))
                alternate_explanation = gr.HTML("")
            with gr.Column(scale=2, elem_classes="progress-card"):
                theory_question = gr.Markdown(
                    _theory_question_markdown(initial_theory_session)
                )
                theory_options = gr.Radio(
                    choices=_theory_option_choices(initial_theory_session),
                    label="Ընտրիր պատասխանը",
                )
                check_theory_button = gr.Button("Ստուգել պատասխանը", variant="primary")
                theory_feedback = gr.HTML("")
        with gr.Row():
            previous_theory_button = gr.Button("← Նախորդ", interactive=False)
            explain_again_button = gr.Button("✨ Բացատրել մեկ այլ ձևով")
            next_theory_button = gr.Button(
                "Հաջորդ բաժինը →", variant="secondary", interactive=False
            )
        theory_completion = gr.HTML("")
        start_practice_button = gr.Button(
            "Անցնել վարժություններին →",
            variant="primary",
            visible=False,
            interactive=False,
        )

    with gr.Column(visible=DEFAULT_LEARNING_STAGE == "practice") as practice_panel:
        with gr.Row():
            with gr.Column(scale=2):
                problem_selector = gr.Dropdown(
                    choices=SELECTOR_CHOICES,
                    value=DEFAULT_ITEM_LABEL,
                    label="Ընտրիր խնդիրը",
                    interactive=True,
                    # Subject changes replace the entire choice set.  Gradio may
                    # briefly submit the browser's stale value before the new
                    # choices reach the frontend; let it reach our callback so
                    # _selector_update() can normalize it to the subject default.
                    allow_custom_value=True,
                )
                problem_display = gr.Markdown(_problem_markdown(DEFAULT_ITEM_LABEL))
                generation_status = gr.Markdown("", visible=False)
            with gr.Column(scale=1, elem_classes="progress-card"):
                progress = gr.Markdown(_progress_markdown(initial_session))

        session_state = gr.State(value=practice_adapter.session_to_dict(initial_session))
        problem_store = gr.State(value=initial_problem_store)
        factor_path = gr.HTML(_factor_path_html(initial_session))
        celebration = gr.HTML("")

        with gr.Row(equal_height=False):
            with gr.Column(scale=2):
                chatbot = gr.Chatbot(
                    value=initial_history,
                    height=390,
                    max_height=520,
                    label="Զրույց",
                    layout="bubble",
                    group_consecutive_messages=False,
                    placeholder="Սկսիր՝ գրելով քո քայլը կամ հարցը։",
                    elem_id="tutor-chat",
                )
                with gr.Row():
                    student_input = gr.Textbox(
                        placeholder="Օրինակ՝ Չգիտեմ՝ ինչից սկսել։",
                        label="Քո պատասխանը",
                        lines=2,
                        scale=5,
                    )
                    send_button = gr.Button("Ուղարկել", variant="primary", scale=1)
        brain_panel = gr.State(value="")

        with gr.Row():
            reset_button = gr.Button("↻ Սկսել նորից")
            next_button = gr.Button("Հաջորդ խնդիրը →", variant="secondary")

        with gr.Accordion("🎬 Սցենարների արագ փորձարկում", open=True):
            demo_intro = gr.Markdown(
                _demo_intro_markdown(SUBJECT_ID, DEFAULT_ITEM_LABEL)
            )
            with gr.Row(elem_classes="demo-prompts"):
                demo_break = gr.Button(initial_demo_prompts[0][0], size="sm")
                demo_wrong = gr.Button(initial_demo_prompts[1][0], size="sm")
                demo_right = gr.Button(initial_demo_prompts[2][0], size="sm")
                demo_definition = gr.Button(initial_demo_prompts[3][0], size="sm")
            with gr.Row(elem_classes="demo-prompts"):
                demo_quotient = gr.Button(initial_demo_prompts[4][0], size="sm")
                demo_answer = gr.Button(initial_demo_prompts[5][0], size="sm")
                demo_verify = gr.Button(initial_demo_prompts[6][0], size="sm")

    with gr.Accordion("Դասագրքի աղբյուր", open=False):
        source = gr.Markdown(_source_markdown(DEFAULT_ITEM_LABEL))

    # Runtime selection and debug status stay internal rather than appearing
    # as presenter controls in the learner-facing application.
    runtime_mode = gr.State(value=DEFAULT_RUNTIME_MODE)
    status = gr.State(value=_status_markdown())

    theory_outputs = [
        theory_content,
        theory_question,
        theory_options,
        theory_feedback,
        theory_progress,
        previous_theory_button,
        next_theory_button,
        start_practice_button,
        theory_state,
        alternate_explanation,
        check_theory_button,
        theory_completion,
    ]
    check_theory_button.click(
        check_theory_answer,
        inputs=[theory_options, theory_state],
        outputs=theory_outputs,
    )
    next_theory_button.click(
        next_theory_section,
        inputs=[theory_state],
        outputs=theory_outputs,
    )
    previous_theory_button.click(
        previous_theory_section,
        inputs=[theory_state],
        outputs=theory_outputs,
    )
    explain_again_button.click(
        explain_theory_again,
        inputs=[theory_state, runtime_mode],
        outputs=[alternate_explanation],
    )
    learning_stage.input(
        switch_learning_stage,
        inputs=[learning_stage, theory_state],
        outputs=[learning_stage, theory_panel, practice_panel, theory_feedback],
    )
    start_practice_button.click(
        begin_practice,
        inputs=[theory_state],
        outputs=[learning_stage, theory_panel, practice_panel, theory_feedback],
    )

    demo_buttons = [
        demo_break,
        demo_wrong,
        demo_right,
        demo_definition,
        demo_quotient,
        demo_answer,
        demo_verify,
    ]
    for index, button in enumerate(demo_buttons):
        button.click(
            lambda selected_subject, selected_item, prompt_index=index: _demo_message(
                prompt_index,
                selected_subject,
                selected_item,
            ),
            inputs=[active_subject_state, problem_selector],
            outputs=[student_input],
        )
    message_inputs = [
        student_input,
        chatbot,
        session_state,
        problem_selector,
        problem_store,
        runtime_mode,
        active_subject_state,
    ]
    message_outputs = [
        student_input,
        chatbot,
        session_state,
        status,
        progress,
        factor_path,
        brain_panel,
        celebration,
        problem_store,
        problem_selector,
    ]
    send_button.click(submit_message, inputs=message_inputs, outputs=message_outputs)
    student_input.submit(submit_message, inputs=message_inputs, outputs=message_outputs)

    problem_outputs = [
        problem_display,
        chatbot,
        session_state,
        status,
        progress,
        source,
        factor_path,
        brain_panel,
        celebration,
        problem_store,
    ]
    # ``select`` is tied to the learner's click and is not re-fired when this
    # callback programmatically replaces the sentinel with the generated item.
    problem_change_event = problem_selector.select(
        generation_activity,
        inputs=[problem_selector],
        outputs=[generation_status],
        queue=False,
        show_progress="hidden",
    ).then(
        select_or_generate_problem,
        inputs=[
            problem_selector,
            session_state,
            chatbot,
            problem_store,
            active_subject_state,
        ],
        outputs=[problem_selector, *problem_outputs],
        trigger_mode="once",
        show_progress="hidden",
    ).then(
        update_demo_controls,
        inputs=[active_subject_state, problem_selector],
        outputs=[demo_intro, *demo_buttons],
    ).then(
        sync_active_chat,
        inputs=[
            active_subject_state,
            problem_selector,
            session_state,
            problem_store,
        ],
        outputs=[chatbot],
    ).then(
        clear_generation_activity,
        outputs=[generation_status],
        show_progress="hidden",
    )
    reset_event = reset_button.click(
        reset_problem,
        inputs=[problem_selector, problem_store, active_subject_state],
        outputs=[*problem_outputs, problem_selector],
    ).then(
        update_demo_controls,
        inputs=[active_subject_state, problem_selector],
        outputs=[demo_intro, *demo_buttons],
    ).then(
        sync_active_chat,
        inputs=[
            active_subject_state,
            problem_selector,
            session_state,
            problem_store,
        ],
        outputs=[chatbot],
    )
    next_problem_event = next_button.click(
        next_problem,
        inputs=[session_state, chatbot, problem_store, active_subject_state],
        outputs=[problem_selector, *problem_outputs],
    ).then(
        update_demo_controls,
        inputs=[active_subject_state, problem_selector],
        outputs=[demo_intro, *demo_buttons],
    ).then(
        sync_active_chat,
        inputs=[
            active_subject_state,
            problem_selector,
            session_state,
            problem_store,
        ],
        outputs=[chatbot],
    )

    subject_switch_outputs = [
        subject_summary,
        active_subject_state,
        theory_store,
        selection_store,
        *theory_outputs,
        problem_selector,
        problem_display,
        chatbot,
        session_state,
        status,
        progress,
        source,
        factor_path,
        brain_panel,
        celebration,
        problem_store,
        demo_intro,
        *demo_buttons,
    ]
    subject_change_event = subject_selector.input(
        change_subject,
        inputs=[
            subject_selector,
            active_subject_state,
            theory_state,
            theory_store,
            problem_selector,
            session_state,
            chatbot,
            problem_store,
            selection_store,
        ],
        outputs=subject_switch_outputs,
        trigger_mode="always_last",
    ).then(
        sync_active_chat,
        inputs=[
            active_subject_state,
            problem_selector,
            session_state,
            problem_store,
        ],
        outputs=[chatbot],
    )


if __name__ == "__main__":
    demo.launch(
        server_name=os.getenv("GRADIO_SERVER_NAME", "127.0.0.1"),
        server_port=int(os.getenv("GRADIO_SERVER_PORT", "7860")),
        theme=gr.themes.Soft(),
        css=APP_CSS,
    )
