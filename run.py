"""Start ContextForge from anywhere: python3 -I run.py [hook|mcp|serve]. -I keeps files of the open project out of the way."""
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
for stream in (sys.stdin, sys.stdout):
    stream.reconfigure(encoding="utf-8")  # Windows would otherwise use an older encoding
from contextforge import __main__  # noqa: E402,F401
