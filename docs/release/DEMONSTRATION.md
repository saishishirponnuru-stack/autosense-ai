# Record the challenge demonstration

**Target:** about 2 minutes 45 seconds. This is an editorial choice, not a confirmed competition time limit. Use the light theme for legibility, capture **only the app viewport**, and use your own narration or the prepared synthetic-voice edition. The UI walkthrough is offline. The saved quantum receipt is real live evidence from an earlier call, not a call made during recording.

For the prepared workspace open [the release candidate](http://127.0.0.1:8768/). For a fresh install follow the [README](../../README.md) and launch `python -m autosense.web` (default port 8765). Use a desktop viewport around 1280 × 960 captured pixels or larger; keep the policy outcome and first hazard visible together during the toggle. A new browser session gives a clean Overview. Do not open environment files, shells containing keys, browser profiles, notifications or an account dashboard on camera.

## Shot list and narration

**0:00–0:10 · Overview.**

“If an AI can prepare a refund, should it be allowed to send the money? I built AutoSense AI to answer those as two different questions: what’s technically feasible, and what the rules actually permit.”

**0:10–0:38 · Assessment Studio → Commerce → Offline example → Run assessment.** Show the conclusion and the permitted scope. Keep this record for the Lab.

“Here two events refer to the same settled order. Classifying the exception and drafting a recommendation are useful jobs for AI. Releasing funds is a different job. The report names the financial approver and shows what can still go wrong. I’m using a labeled offline example so you can reproduce this walkthrough without a key. In live mode the same workflow gets structured analysis from Gemini through LangChain.”

**0:38–1:03 · Studio → Healthcare → unsigned documentation draft → Offline → Run.** Jump to Technical findings and show the two lists.

“For medical automation, possible is not the same as safe. An unsigned draft can help organize source material, but it can also leave out an important fact or encourage overreliance. Here are exactly five advantages and five disadvantages. The clinician checks the original material and owns the decision. The app doesn’t diagnose, prescribe or decide treatment.”

**1:03–1:28 · Studio → Quantum → Offline → Run.** Follow the Low, Medium and High tier links. [Comparison view](../assets/quantum-comparison.jpg).

“The third task compares AI and quantum computing for ticket routing, fulfillment slots and molecular research. Each tier has five matched axes, so that’s thirty points, not five points shared across three tasks. The app fixes the axes, not the answer. A proposed quantum method is a research possibility, not evidence that it runs faster. A useful comparison says what to benchmark against a classical baseline.”

**1:28–2:11 · Return to the Commerce record → Simulate safeguards.** Show baseline. Scroll so **Idempotency**, **Duplicate payment** and both outcomes are visible. Enable Idempotency. Open **Compare decision traces**.

“This is the distinction I most wanted to make visible. Duplicate-payment exposure starts open. I’ll add one hypothetical safeguard: idempotency. Now that exposure is reduced. Look at the disposition: financial approval is still required. A matching key can prevent a repeated effect; it can’t establish that the customer is owed money or authorize a transfer. No money moved, the original assessment didn’t change, and this recalculation didn’t use Gemini. The trace explains why the approval rule still applies.”

**2:11–2:38 · Diagnostics → the [saved live quantum text report](../../examples/outputs/runs/8bdb4465-5db2-4e04-88c1-a083995705e4/task-3-quantum.txt).** Open the local file before screen-sharing; show the title, then scroll to Run details.

“Diagnostics distinguishes configured from verified without making a paid probe. This separate saved report really did come from Gemini: quantum-v5, one transport attempt. You can inspect its evidence and verify its report files and replay the policy locally. That checks consistency, not scientific truth or a digital signature.”

**2:38–end · Return to Overview.**

“The CLI runs all three tasks without the web app. The release has 159 passing offline tests, and I tested installation on Windows and Ubuntu under WSL. Gemini explains what might be feasible. Deterministic policy explains what the rules allow and why. A recommendation is not an authorization.”

## Submission description

**Standard:** AutoSense AI answers the SelfAttention challenge across e-commerce, healthcare and quantum computing. Versioned LangChain prompts request structured Gemini analysis; local validation checks the domain contract and evidence references. An independent risk and policy engine then evaluates hazards, safeguards and required oversight. Compare all 30 quantum-versus-AI points, inspect the five healthcare pros and cons, or try the refund simulator: idempotency reduces duplicate-payment exposure without granting financial authority. Run the CLI without a browser, explore the local web application, and verify exported reports through deterministic policy replay.

**Short:** AutoSense AI combines Gemini/LangChain assessments with deterministic risk policy for commerce, healthcare and quantum comparisons. Its simulator shows why reducing risk does not grant authority.

**Before upload:** review the actual recording, particularly clinical wording, source labels, report counts and any visible personal information. Review the synthetic narration or replace it with your own if desired. Do not call the recording a new Gemini run. Copy the actual viewable YouTube URL after upload; there is no placeholder URL to submit.

## YouTube upload package

**Title:** AutoSense AI | When automation reduces risk but cannot grant approval

**Description:** Can AI prepare a refund without being allowed to release the money? This walkthrough of AutoSense AI shows the three SelfAttention challenge tasks, structured Gemini/LangChain analysis, and the independent policy decisions behind each recommendation. The app interactions use offline examples. The final quantum report is previously generated live evidence. The narrated edition uses a stock synthetic US English male voice ([Piper, Bryce medium](https://huggingface.co/rhasspy/piper-voices/blob/main/en/en_US/bryce/medium/MODEL_CARD)), not the developer's voice. [Explore the code and reproduce the examples](https://github.com/saishishirponnuru-stack/autosense-ai).

**Chapters:**
- 0:00 Feasibility versus authority
- 0:10 Commerce: prepare, do not release
- 0:38 Healthcare: support with independent review
- 1:03 Quantum: fifteen matched pairs
- 1:28 Scenario Lab: reduce exposure, retain approval
- 2:11 Diagnostics and saved live evidence
- 2:38 What the policy explains

**Upload:** Select the local narrated MP4 in YouTube Studio, use the title and description above, and import the **narrated** English SRT (its timings match the spoken segments). Check the refund transition near 1:45 and the live provenance scene near 2:28 in preview. Confirm visibility and signed-out access before using the real watch URL. The source capture and its original captions remain separate.
