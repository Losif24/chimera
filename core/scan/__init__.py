"""Leer el código y quedarse con los hechos.  Nada de esto sabe de Qt ni de SQL."""
from __future__ import annotations

from .pipeline import scan_all
from .roles import Verdict, classify
from .scanner import BUILD_EXT, BUILD_NAMES, NOISE, kind_of, scan
from .source import SourceText
from .walker import MAX_BYTES, SKIP_DIRS, walk

__all__ = ["scan", "scan_all", "walk", "kind_of", "classify", "Verdict",
           "SourceText", "SKIP_DIRS", "MAX_BYTES", "BUILD_EXT", "BUILD_NAMES",
           "NOISE"]
