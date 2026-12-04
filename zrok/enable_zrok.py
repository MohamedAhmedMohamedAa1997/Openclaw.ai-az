#!/usr/bin/env python3
"""Enable the zrok2 environment using the stored custom.zrok account token.

The token is never printed or written anywhere. It is fetched as an
hsurr: surrogate from authd and passed to zrok2 via subprocess argv; the
runtime swaps the surrogate for the real token on egress to api-v2.zrok.io
(a registered host for custom.zrok). Run only after the custom.zrok
credential is connected (the device-browser registration task).

Exit 0 on success (environment enabled, ~/.zrok2 created).
Exit 2 when the credential is not connected yet.
Any other exit code is zrok2's own exit code.
"""
import subprocess
import sys

sys.path.insert(0, "/opt/muse/skills/custom-connector-setup/bin")
from dynamic_credentials import dynamic_credential_entry, DynamicCredentialError

ZROK = "/home/hatch/workspace/android-app/zrok/zrok2"


def main():
    try:
        entry = dynamic_credential_entry("custom.zrok")
    except DynamicCredentialError as exc:
        print("custom.zrok not connected:", exc)
        return 2
    token = str(entry["surrogate"]).strip()
    if not token.startswith("hsurr:"):
        print("unexpected surrogate format")
        return 2
    proc = subprocess.run(
        [ZROK, "enable", "--headless", token, "-d", "museclaw-server"],
        capture_output=True, text=True, timeout=180,
    )
    out = (proc.stdout + proc.stderr).replace(token, "<surrogate>")
    print(out)
    print("exit:", proc.returncode)
    return proc.returncode


if __name__ == "__main__":
    sys.exit(main())
