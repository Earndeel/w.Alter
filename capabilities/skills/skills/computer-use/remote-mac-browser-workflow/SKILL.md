---
name: remote-mac-browser-workflow
description: Use when an authorized browser task on a remote Mac requires both SSH access from the VM over Tailscale and Playwright over CDP because native browser tools failed or the task needs an existing Chromium session.
type: workflow
requires: [ssh-mac-remote-control, playwright-cdp-browser-control]
---

# Remote Mac Browser Workflow

Use this chain only when both remote Mac access and CDP browser control are needed. If native tools can complete the task in the required session, use them instead. If the browser runs on the VM and does not depend on the Mac, use the browser sub-skill alone.

## 1. Establish remote Mac access

Load `ssh-mac-remote-control` with `skill_read`. Establish or repair the authorized SSH connection from the VM. Before proceeding, verify the host identity and confirm that a harmless remote command returns the expected Mac and account. Stop if identity cannot be verified or access is denied.

**Hand off to step 2:** the verified SSH target and account, the working route, and any forwarding constraints. Carry forward the intended browser, profile, and site, plus whether an existing session must be preserved. Do not pass credentials or session secrets.

## 2. Attach to the intended browser

Load `playwright-cdp-browser-control` with `skill_read`. Use its remote-Mac procedure with the verified SSH route, not the VM-local browser procedure. Reuse an approved CDP endpoint or establish one through a private SSH forward. Ask before restarting an active browser or making changes that could disrupt the user's session.

**Check before acting:** From the Playwright runtime, verify that the forwarded endpoint responds and that the attached browser, profile or signed-in session, and target tab match the task. Keep the debugging endpoint off public interfaces. If SSH fails, return to step 1; if SSH works but CDP fails, diagnose the endpoint in step 2. Do not substitute another browser or profile silently.

## 3. Verify the result and clean up

Use the loaded browser sub-skill to perform the requested interaction and verify the outcome in the intended tab. If disconnected after a submission or other state-changing action, recheck the page state before retrying. Report the verified result or the specific blocker. Release only temporary connections created for this run; leave shared tunnels, browser sessions, and profiles intact.
