"""The suite runs wherever the host runs it — including an unattended session (ASAG-423 fix run 2, review
round 3): the host's own headless marks must not decide the hook's behavior here, or a gate run from a Multica
run fails. Each test that needs a headless env passes it explicitly; the detection test owns that."""
import os

for _mark in ("CLAUDE_CODE_SESSION_ATTENDED", "AS_AGREED_HEADLESS"):
    os.environ.pop(_mark, None)
