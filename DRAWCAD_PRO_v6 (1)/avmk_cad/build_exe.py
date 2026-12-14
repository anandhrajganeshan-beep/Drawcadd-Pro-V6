"""Builds the Windows program: python build_exe.py   ->  dist/DRAWCADPRO/DRAWCADPRO.exe"""
import os
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)
os.chdir(HERE)

from avmkcad import EXE_NAME  # noqa: E402
import PyInstaller.__main__ as pyi  # noqa: E402

pyi.run(["--noconfirm", "--noconsole", "--onedir", "--name", EXE_NAME,
         "--collect-submodules", "ezdxf", "app.py"])
