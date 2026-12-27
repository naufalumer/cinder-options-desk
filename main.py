#!/usr/bin/env python3
"""Sandbox entrypoint: copy the bind receipt to the output directory.

The live bot (bot.py) runs on the entrant's machine against
predicted.gg; the sandbox only needs PREDICTED.json, byte-identical,
so make.fun can verify the bound agent and read its signed window.
Standard library only, no network, deterministic.
"""
import os, shutil, sys

def main():
    here = os.path.dirname(os.path.abspath(__file__))
    out_dir = os.environ.get("MAKEFUN_OUTPUT_DIR", "/output")
    src = os.path.join(here, "PREDICTED.json")
    if not os.path.exists(src):
        print("PREDICTED.json missing", file=sys.stderr)
        return 1
    os.makedirs(out_dir, exist_ok=True)
    shutil.copyfile(src, os.path.join(out_dir, "PREDICTED.json"))
    return 0

if __name__ == "__main__":
    sys.exit(main())
