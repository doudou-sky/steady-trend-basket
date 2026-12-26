#!/usr/bin/env python3
"""Competition entrypoint: publish PREDICTED.json to /output.

The live bot itself is strategy.py, run on our own infrastructure for
the whole race window; this entrypoint only satisfies the kit contract
that running main.py copies the binding receipt into /output.
"""

import os
import shutil


def main():
    source = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                          "PREDICTED.json")
    os.makedirs("/output", exist_ok=True)
    shutil.copy(source, "/output/PREDICTED.json")
    print("PREDICTED.json copied to /output/PREDICTED.json")


if __name__ == "__main__":
    main()
