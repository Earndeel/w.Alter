---
name: scena-gated-video-workflow
description: Use when building, changing, or debugging a Scena video flow that spans Cloudflare serverless runtime, conversational brief and launch approvals, and video execution or delivery.
type: workflow
requires: [scena-cloudflare-serverless, conversational-workflow-orchestration, scena-video-factory]
---

# Scena Gated Video Workflow

Use this chain when a change or incident crosses all three layers, such as a Telegram brief that validates but never launches, or an approved video job whose callback does not resume the workflow. For work confined to one layer, use that sub-skill directly. Follow the steps below in order; loading a skill or diagnosing a run does not authorize production work.

## 1. Establish the runtime context

Load `scena-cloudflare-serverless` with `skill_read`. Identify the environment, entry point, tenant, and durable state that owns the request. For an existing run, trace the request through the Worker and database to the last confirmed transition. For a new flow, identify where each transition will be stored.

**Hand off to Step 2:** A redacted runtime snapshot with the environment, entry point, tenant and project references, any run or job references, the expected outcome, and the last confirmed state or proposed starting state.

**Check before continuing:** Verify that the references belong to the same tenant and environment. Distinguish Telegram chat runs from SaaS pipeline runs. If the state is missing, stale, or contradictory, reconcile it before treating it as evidence of approval or execution. Pass identifiers and observations, not credentials or token-bearing URLs.

## 2. Define or verify the approval contract

Load `conversational-workflow-orchestration` with `skill_read`. Use the runtime snapshot to map the brief, its durable validation, the separate launch decision, and the ordered execution steps. For a repair, locate the first transition where observed behavior diverges from that contract.

**Hand off to Step 3:** The selected workflow and brief revision, durable project/run reference or expected write, cost estimate, launch approval status, and the first eligible step with its required inputs and expected outputs. Name any later human review points.

**Check before continuing:** Brief validation must be durably confirmed and must not authorize spending. Launch approval must be explicit, separate, and tied to the current brief and estimate. Missing approval does not block design, read-only diagnosis, or mocked tests, but it blocks live generation. Do not use an old run or an approval for a superseded brief to fill the gap.

## 3. Connect the approved step to the video runtime

Load `scena-video-factory` with `skill_read`. Map the eligible step to the configured provider and runner for this tenant and entry point. For asynchronous work, verify that the callback can resume the exact submitted step and that duplicate delivery cannot advance it twice. If execution exposes a mismatch in runtime ownership or approval state, return to Step 1 or Step 2 respectively before resubmitting.

**Check before live submission:** Re-read durable state. Confirm the same tenant, workflow, brief revision, launch approval, and eligible step; confirm required inputs and any intervening review are satisfied. If submission outcome is uncertain, reconcile the existing job before retrying.

**Final handoff:** Report the correlated run, step, and job references; the last verified state; and the next action, if any. Verify the affected path from intake through approval to execution or deliberate blocking. Distinguish a submitted job from a verified output, and distinguish mocked evidence from live verification.
