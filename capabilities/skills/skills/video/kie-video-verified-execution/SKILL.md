---
name: kie-video-verified-execution
description: "Use when a Kie.ai video task depends on current pricing, availability, or model compatibility and an account-only check may require a safe authentication fallback."
type: workflow
requires: [kie-video-generation-operations, research-evidence-verification, authenticated-session-fallbacks]
---

# Kie video verified execution

Run the steps in order: scope the video operation, verify the facts that determine whether it can proceed, then resolve any remaining account-access blocker. Skip the fallback if access is already verified or public evidence is sufficient. A research-only request ends with findings, not a generation task.

## 1. Scope the operation

Load kie-video-generation-operations with skill_read. Capture the requested outcome, exact provider and model route, output requirements, budget and authorization limits, and any existing task ID. Identify which facts need live verification and which, if any, require account access. Keep new paid submissions on hold.

**Handoff to step 2:** Pass the proposed route, hard constraints, open claims, and authorization limits. Check that the brief distinguishes a new generation from work on an existing task. Do not turn an unverified capability or an alternate model into the plan.

## 2. Verify the decision-critical facts

Load research-evidence-verification with skill_read. Check the open claims against current primary sources. Record each finding with its source, check date, evidence label, and the exact route and configuration it covers. Keep public pricing and documented capabilities separate from account-specific balance, entitlement, or availability.

**Gate before step 3:** If evidence rules out a hard requirement, stop and explain why. If a required fact remains unknown because cookies did not establish an authenticated session, pass only the service, intended account, missing fact, observed blocker, and authorized read-only scope to step 3. If no access blocker remains, skip step 3. Unresolved hard requirements still block a new submission.

## 3. Resolve the account-access blocker

Load authenticated-session-fallbacks with skill_read. Use only authorized, read-only fallback paths. Verify the intended account and retrieve only the missing fact. Stop at an identity challenge, ambiguous account choice, or unapproved side effect. Never include credentials or session material in a handoff.

**Handoff back to verification:** Return the verified fact with its source, date, and account context, or report the precise blocker and what remains unknown. Reassess the evidence in step 2: a receipt can document a past charge but does not establish a current balance or entitlement. Restored access is not authorization to spend.

## Resume or report

Return to the already-loaded video operations skill only for the action the user authorized. Before a new paid submission, confirm that the exact route, evidence, account balance, and scope support the run within the authorized budget. After submission, continue from the recorded task ID rather than creating a duplicate. Keep accepted, completed, and delivered distinct; report delivery only after download and output QA. Report the observed charge when available, separately from any quote. If blocked, report what was verified, what remains unknown, and the smallest safe next step.
