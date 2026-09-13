"""Los lenguajes que este programa entiende, y cómo se pregunta por ellos."""
from __future__ import annotations

from .definitions import REGISTRY
from .spec import LanguageRegistry, LanguageSpec


def of(ext: str) -> LanguageSpec | None:
    """El lenguaje de una extensión, o None si no es código que sepamos leer."""
    return REGISTRY.of(ext)


def source_extensions() -> frozenset[str]:
    return REGISTRY.extensions


def names() -> list[str]:
    return [spec.name for spec in REGISTRY]


__all__ = ["REGISTRY", "LanguageRegistry", "LanguageSpec",
           "of", "source_extensions", "names"]
