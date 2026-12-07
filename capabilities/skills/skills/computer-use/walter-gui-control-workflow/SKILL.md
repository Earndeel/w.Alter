---
name: walter-gui-control-workflow
description: Use when Monsieur needs Walter Operator to inspect or manipulate a GUI, with background control preferred and approved visible control of his Mac available if needed.
type: workflow
requires: [walter-computer-use, computer-use, mac-computer-use-ssh]
---

# Walter GUI Control Workflow

Use this chain for a specific app, window, dialog, device surface, file picker, or browser chrome. Do not use it for research or DOM-only browser tasks. Run the stages in order, loading each sub-skill only when its stage is reached. Stop as soon as the requested outcome is verified; reaching the SSH stage is not required.

## 1. Identify the target with Walter Operator

Load `walter-computer-use` with `skill_read`.

Hermes defines the authorized scope and what would count as success. Ask Walter Operator to identify the device and session, locate the intended surface, and report its current state and any blockers. Hermes chooses the next action from those observations.

**Check before proceeding:** Is this the right device, session, and surface? Is the requested state already present? If the target is ambiguous or a prompt requires user intervention, resolve that before sending input.

**Hand off to step 2:** The device/session and app/window identity, the current observation, the next authorized action, the expected visible result, and any known capability limits or blockers.

## 2. Attempt and verify background control

Load `computer-use` with `skill_read`.

Capture the intended surface afresh and follow the sub-skill’s background-first procedure. Use its returned signals to decide whether to verify, retry through a supported route, or stop. If an action may have landed, inspect the current state before repeating it or switching tools.

**Check before proceeding:** Stop if the requested outcome is verified. Continue to step 3 only if the same authorized task still needs visible input on Monsieur’s Mac, the evidence shows the background route is insufficient, and the SSH screen server is an appropriate route. A refusal, missing approval, or protected prompt is not a reason to switch tools to get around it.

**Hand off to step 3:** The Mac/session and intended surface, the last verified state, what was attempted and what actually changed, the signal that justifies switching routes, and the smallest remaining action with its success criterion. Pass target descriptions, not element handles or coordinates from the previous tool.

## 3. Complete the remaining work through the Mac screen server

Load `mac-computer-use-ssh` with `skill_read`.

Check server readiness and inspect a fresh screenshot of the intended session. If the remaining action is still necessary, obtain the sub-skill’s task-bound approval before visible input. Reconfirm the live target immediately before acting, and verify the result with a fresh screenshot afterward. If the target changes, approval is absent or expires, or the result cannot be established, stop rather than acting blindly. Release visible control when done or when stopping.

## Close out

Hermes reports the verified outcome and any remaining blocker or user action. Distinguish input delivery from confirmed success.
