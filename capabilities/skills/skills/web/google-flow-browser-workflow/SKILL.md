---
name: google-flow-browser-workflow
description: Use when Monsieur wants to open his Google Flow account, verify live credits or model access, or generate, continue, or export a video through an authenticated browser session.
type: workflow
requires: [google-flow-authenticated-access, web-service-browser, camoufox-max-api-current]
---

# Google Flow browser workflow

Use this chain for live work in Monsieur’s Flow account. Do not use it for general Flow questions, prompt drafting alone, or unrelated account tasks. Load the sub-skills in the order below. This workflow defines the handoffs and checks; the loaded skills supply the procedures.

## 1. Define the Flow task

load google-flow-authenticated-access with skill_read

Classify the request as open account, verify credits or model access, generate, continue, or export. Record the intended account, exact project or asset if supplied, requested outcome, allowed actions, and any approved spend limits. Preserve a supplied continuation edit URL as the target. Determine which Flow-specific checks and approvals apply before any write or spend.

**Check before handoff:** Account and access checks are read-only. Export does not authorize a new render. A generation or continuation request authorizes only the work within its scope; it does not authorize purchases or publishing. If a missing detail prevents identifying the target or authorizing a consequential action, pause before that action.

**Hand off to step 2:** Target route and identifiers, expected account, task type, authorized actions and limits, and required live evidence. Use headless browsing unless Monsieur explicitly authorizes a different interaction surface for this task.

## 2. Establish authenticated browser access

load web-service-browser with skill_read

Use the current managed browser sign-in path, not historical manual credential extraction. Open the requested Flow route in a scoped, headless session. Keep credentials and cookies inside the broker; pass only opaque browser handles and non-secret metadata.

**Check before handoff:** Confirm the live page belongs to the expected account and resolves to the intended Flow route or asset. A successful connection or broker status alone does not prove authentication. If the account is wrong, the target cannot be verified, or human sign-in or a platform challenge is required, stop and report the blocker. Do not switch to a visible browser without consent.

**Hand off to step 3:** The live session and tab handles, resolved route, account and target verification status, latest snapshot or evidence reference, original task scope, and responsibility for closing the workflow-owned tab.

## 3. Execute and verify in Camoufox Max

load camoufox-max-api-current with skill_read

Before direct automation, verify the active runtime is healthy and that the handed-off tab belongs to the same authenticated context. Refresh the live view before using controls. Use the Camoufox skill for browser mechanics and troubleshooting, and the Flow skill from step 1 for product decisions and authorization. If recovery replaces the session, return to step 2 and reverify the account and target before resuming.

- **Open or verify:** Report only what the live account shows. Give an exact credit balance only if it is visible in a refreshed account view. Distinguish model availability from verified generation settings. Do not create a project or submit a job.
- **Generate or continue:** Immediately before submission, verify the exact target, prompt, inputs, settings, displayed cost, live balance, and applicable approvals. Record the submission and reconcile it against live job or asset evidence. If the result is ambiguous, inspect the current state before considering any retry; do not submit twice on the strength of a timeout or a click response.
- **Export:** Match the output to the requested asset in the authenticated context and validate the downloaded file before reporting delivery. A completed tile or a playable preview is not proof of a verified export.

**Finish:** Report the verified result, any observed spend, artifact location if applicable, and anything still unresolved. Do not include credentials or signed URLs. Close workflow-owned tabs on success or failure without closing unrelated tabs or sessions.
