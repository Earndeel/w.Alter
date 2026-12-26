---
name: vault-gated-authenticated-browsing
description: Use when a W.Alter task combines Bitwarden/Vaultwarden maintenance or account verification with authorized browsing in Monsieur’s existing Brave session, and may require Monsieur to complete a sensitive browser step.
type: workflow
requires: [bitwarden-integration, human-in-the-loop-gate, webtop-authenticated-browsing]
---

# Vault → Human Gate → Authenticated Browsing

Use this chain when the vault outcome informs the browser task—for example, verifying a maintenance result in the web interface or confirming which account to use before continuing. Use the relevant sub-skill alone for vault-only maintenance, ordinary browsing, or a standalone Camoufox, Webtop CDP, or France-exit check. Do not open the vault or prompt Monsieur just to run every stage.

## 1. Establish vault and account readiness

Load `bitwarden-integration` with `skill_read`. Run only the maintenance or account lookup needed for the request. Before handing off, verify the expected server and account, a fresh sync if a lookup was needed, and the maintenance result if browser work depends on it. Ask Monsieur to resolve any account ambiguity. Stop if a required check fails.

**Handoff to the gate:** the requested browser action, expected first-party origin and account label, verified vault status, and any known sensitive boundary. Pass no passwords, codes, tokens, cookies, or raw vault records.

## 2. Arm the human gate

Load `human-in-the-loop-gate` with `skill_read` before loading the browsing skill. If the exact sensitive page is already ready, verify the origin and account context, then let Monsieur complete the step there. If preparation is still needed, mark the gate as armed and defer the prompt until stage 3 reaches the verified page. If the existing login is sufficient and no sensitive step appears, no prompt is needed.

**Handoff to browsing:** the expected origin and account, intended action, and gate state: armed, completed pending fresh verification, or stopped. Completion means Monsieur reports doing the step himself; it is not permission for W.Alter to enter a secret or perform a different sensitive action. Cancellation stops the workflow. An expired or ambiguous handoff does not permit continuation.

## 3. Browse, pause at boundaries, and verify

Load `webtop-authenticated-browsing` with `skill_read`. Use the supported managed existing-session path; never extract or transfer cookies yourself. Verify the selected browser and effective France exit before authenticated navigation; stop if the expected route cannot be verified or the browser would fall back to a direct connection.

Prepare only non-sensitive controls. If a password, MFA, CAPTCHA, consent, payment, or another human-only step appears, pause on the verified page and invoke stage 2 before proceeding. After Monsieur completes it, discard old page references and verify the current first-party origin, intended account, and next control from fresh browser state. If the session lands on the wrong account or an unexpected origin, stop rather than guessing. Each new sensitive boundary needs its own gate.

Continue only within the original request. Report success only when fresh first-party evidence confirms the requested outcome; otherwise report what was verified and what remains blocked. Keep secrets and session material out of all handoffs and reports.
