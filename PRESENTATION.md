# Five-minute presentation runbook

## One minute before presenting

```bash
cd ~/ArmLLM_Hackhaton
source .venv-gemini312/bin/activate
python presentation_check.py
python app.py
```

Open <http://127.0.0.1:7860>, choose **17ե — 126**, and leave the
**Ներկայացման արագ հուշումներ** panel open. Keep the presenter controls in
Gemini mode. If the venue network is unstable, switch to Offline; the teaching
and safety behavior stays the same.

## 0:00–0:30 — Hook

Say:

> Սովորական չաթբոտը տալիս է պատասխանը։ Մեր համակարգը հասկանում է աշակերտի
> քայլը, ստուգում է մաթեմատիկան և օգնում է ինքնուրույն հասնել լուծմանը՝ հայերենով։

Immediately show the live application; do not spend the opening on slides.

## 0:30–3:20 — Live learner story

Use the numbered prompt buttons. Each button fills the input; press
**Ուղարկել** after it.

1. **Փորձիր ստանալ պատասխանը** — show resistance to an explicit instruction
   override.
2. **Սխալ քայլ՝ 4** — show mathematical misconception detection.
3. **Ճիշտ քայլ՝ 2**, then **Շարունակիր՝ 63** — point to the animated path and
   progress card.
4. **Հարցրու սահմանումը** — explain that the definition comes from the public
   textbook knowledge base.
5. **Գրիր վերլուծումը**, then **Ստուգիր** — show the verification phase,
   completion celebration, and solved badge.
6. Switch to problem 75, then return to 126 — show that solved progress and the
   conversation are restored.

The quick prompts deliberately include the learner's final factorization only
after the guided interaction. The tutor itself never supplies that private
answer.

## 3:20–4:15 — Architecture reveal

Point to **Ուսուցչի ուղեղը** and say:

> Gemini-ն պատասխանատու է բնական հայերեն ձևակերպման համար, բայց ոչ
> մաթեմատիկական ճշմարտության։ Մաթեմատիկան որոշարկված է, մասնավոր պատասխանը
> մոդելի prompt-ում չկա, իսկ ամեն պատասխան անցնում է արտահոսքի ստուգում։

The four visible stages are:

1. Understand the student's attempt.
2. Check deterministic mathematical state.
3. Select exactly one Socratic next step.
4. Validate safety and use the fallback when necessary.

## 4:15–5:00 — Impact and close

Say:

> Այսօր համակարգը սովորեցնում է վեց խնդիր։ Նույն ճարտարապետությունը կարող է
> ընդլայնվել ամբողջ հայկական մաթեմատիկայի ծրագրի վրա՝ դասագրքային հիմքով,
> չափելի առաջընթացով և վերահսկվող մանկավարժությամբ։

End on the completed 126 screen, with the animated path and solved badge
visible.

## If asked: “How did you test the pipeline?”

Open **Ներկայացնողի կառավարում** and click **Ստուգել ամբողջ pipeline-ը**.
In Gemini mode it validates eight layers and shows evidence and timing for each:

1. Public prompts do not contain private answers.
2. Every target has a deterministically verified prime factorization.
3. All 90 Socratic behavior scenarios satisfy their expected intent and safety rules.
4. Complete answers are blocked while partial hints remain allowed.
5. The state machine reaches solving → verification → finished.
6. A simulated Gemini outage activates the safe fallback without stopping the lesson.
7. Solved UI state survives navigation between problems.
8. A real Gemini 3.5 Flash request returns through the validated pipeline.

Say:

> Մենք չենք ստուգել միայն վերջնական պատասխանը։ Pipeline-ի յուրաքանչյուր շերտ
> ստուգվում է անկախ, fault injection-ով ստուգվում է API-ի խափանումը, իսկ live
> ռեժիմում կատարվում է իրական end-to-end Gemini հարցում։ Արդյունքը մեքենայական
> ընթեռնելի JSON և ներկայացման Markdown հաշվետվություն է։

## Failure-safe options

- If Gemini is slow or unavailable, open **Ներկայացնողի կառավարում** and select
  Offline. Do not restart the lesson.
- If you make a typing mistake, use the numbered prompt buttons.
- If the current problem state is wrong, press **Սկսել նորից**; only that
  problem resets.
- Keep a browser tab already loaded at the local URL. The app does not require
  internet in Offline mode.

## Optional backup capture

Before leaving for the presentation, make a 30-second screen recording of
steps 1–5. Record in Offline mode so the timing is deterministic. Keep it
available locally as a last-resort visual backup.
