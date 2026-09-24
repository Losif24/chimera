"""
source.py — el texto de un archivo, preparado UNA vez.

Aquí vive el ahorro más grande del indexado.  El diseño anterior partía el
archivo en líneas dentro del bucle de símbolos y contaba los saltos de línea
desde el principio para saber en qué línea caía cada uno: las dos cosas son
lineales sobre el archivo entero, y hacerlas por símbolo convierte un trabajo de
O(archivo) en O(archivo × símbolos).  En un `.cpp` de tres mil líneas con
doscientos métodos eso son seiscientas mil líneas recorridas para averiguar
doscientos números.

Se parte una vez, se guardan los desplazamientos de cada línea y a partir de ahí
«¿en qué línea está esta posición?» es una búsqueda binaria.
"""
from __future__ import annotations

from bisect import bisect_right
from dataclasses import dataclass
from functools import cached_property

from ..langs import LanguageSpec

#: Aperturas de comentario que no son el comentario de línea del lenguaje.
_COMMENT_STARTS = ("*", "/*", "///", '"""', "'''", "--")
#: Lo que sobra al principio y al final de una línea de comentario.  Incluye
#: los caracteres de caja porque muchos archivos separan sus bloques con una
#: regla («// ═════════») y sin quitarlos la «descripción» del archivo salía
#: siendo la propia raya.
_TRIM = "─═━┄┈·~_-=*#+ \t"


@dataclass
class SourceText:
    """Un archivo leído, con todo lo que cuesta calcular ya calculado."""

    raw: str
    spec: LanguageSpec

    @cached_property
    def lines(self) -> list[str]:
        return self.raw.splitlines()

    @cached_property
    def line_starts(self) -> list[int]:
        """Desplazamiento del primer carácter de cada línea."""
        starts, pos = [0], self.raw.find("\n")
        while pos >= 0:
            starts.append(pos + 1)
            pos = self.raw.find("\n", pos + 1)
        return starts

    @cached_property
    def code(self) -> str:
        """El texto con comentarios y cadenas en blanco, misma longitud.

        Se busca aquí y se lee en `raw`: las dos cadenas miden lo mismo, así que
        una posición vale para las dos.
        """
        return self.spec.blank(self.raw)

    @cached_property
    def line_count(self) -> int:
        return self.raw.count("\n") + 1

    def line_of(self, offset: int) -> int:
        """Número de línea (desde 1) de una posición.  Búsqueda binaria."""
        return bisect_right(self.line_starts, offset)

    def line_text(self, number: int) -> str:
        """El texto de una línea (desde 1), o cadena vacía si no existe."""
        if 1 <= number <= len(self.lines):
            return self.lines[number - 1]
        return ""

    def indent_of(self, number: int) -> int:
        line = self.line_text(number)
        return len(line) - len(line.lstrip())

    # ── documentación ───────────────────────────────────────────────────────
    def file_doc(self, limit: int = 6) -> str:
        """El primer bloque de comentario del archivo.

        Es la mejor descripción que existe de un archivo, y no la escribe un
        resumidor automático: la escribió quien lo hizo.
        """
        docstring = self._module_docstring(limit)
        if docstring:
            return docstring
        out: list[str] = []
        for line in self.lines[:80]:
            stripped = self._uncomment(line.strip())
            if stripped is None:
                if out:
                    break
                continue
            if stripped:
                out.append(stripped)
            if len(out) >= limit:
                break
        return " ".join(out)[:400]

    def _module_docstring(self, limit: int) -> str:
        """El docstring de módulo, antes de todo código: su primer párrafo, sin las comillas.

        Sin esto, uno de varias líneas no se leía y la descripción era la de la primera clase."""
        triples = getattr(self.spec, "triple_quotes", ())
        if not triples:
            return ""
        for i, line in enumerate(self.lines[:40]):
            text = line.strip()
            if not text or text.startswith("#"):
                continue            # shebang, codificación, comentarios sueltos
            abre = next((t for t in triples if text.lstrip("rRuUbB").startswith(t)), None)
            if abre is None:
                return ""
            resto = text.lstrip("rRuUbB")[len(abre):]
            out: list[str] = []
            for siguiente in self.lines[i + 1:i + 60]:
                fin = resto.find(abre)
                trozo = (resto if fin < 0 else resto[:fin]).strip()
                if not trozo and out:
                    break           # el primer párrafo basta
                if trozo:
                    out.append(trozo)
                if fin >= 0 or len(out) >= limit:
                    break
                resto = siguiente.strip()
            return " ".join(out)[:400]
        return ""

    def doc_above(self, line_number: int, limit: int = 3) -> str:
        """El comentario que hay JUSTO encima de una definición.

        Se sube línea a línea mientras sigan siendo comentario.  Es la
        explicación que escribió quien hizo la función y vale más que cualquier
        resumen: dice el POR QUÉ, que es lo único que no se deduce leyendo el
        cuerpo.

        Se recoge subiendo, así que al final se le da la vuelta y se toman las
        PRIMERAS líneas: en un comentario largo la primera frase dice el tema y
        las de abajo son el detalle.  Quedarse con la cola era resumir por el
        final.
        """
        out: list[str] = []
        for number in range(line_number - 1, 0, -1):
            stripped = self._uncomment(self.lines[number - 1].strip())
            if stripped is None:
                break
            if not stripped:
                if out:
                    break
                continue
            out.append(stripped)
            if len(out) >= 14:          # el bloque entero, no las tres de abajo
                break
        return " ".join(reversed(out[-limit:] if len(out) > limit else out))[:220] \
            if out else ""

    def doc_below(self, line_number: int, limit: int = 3) -> str:
        """La documentación que va DENTRO, justo debajo de la firma.

        Es como se documenta en Python, Rust, Go, Swift o Dart: el comentario no
        va encima de la función, va dentro.  Buscar sólo hacia arriba dejaba sin
        descripción a proyectos enteros.
        """
        out: list[str] = []
        for number in range(line_number + 1, min(line_number + 6, len(self.lines)) + 1):
            text = self.lines[number - 1].strip()
            if not text:
                if out:
                    break
                continue
            for triple in self.spec.triple_quotes:
                if text.startswith(triple):
                    body = text[len(triple):].strip().rstrip(triple).strip()
                    if body:
                        out.append(body)
                    elif number < len(self.lines):
                        out.append(self.lines[number].strip())
                    return " ".join(out)[:220]
            stripped = self._uncomment(text)
            if not stripped:
                break
            out.append(stripped)
            if len(out) >= limit:
                break
        return " ".join(out)[:220]

    def _uncomment(self, text: str) -> str | None:
        """El contenido de una línea de comentario.

        Devuelve el texto limpio si la línea ES comentario, `""` si está en
        blanco y `None` si es código — que es la señal de parar de subir.
        """
        if not text:
            return ""
        marker = self.spec.line_comment
        if marker and text.startswith(marker):
            return text[len(marker):].strip().strip(_TRIM)
        if text.startswith(_COMMENT_STARTS):
            limpio = text.lstrip("*/-\"' \t")
            # Un docstring de una línea también cierra con comillas: fuera las dos puntas.
            return (limpio.rstrip("\"'") if text[0] in "\"'" else limpio).strip(_TRIM)
        if text.endswith("*/"):
            return text.strip("*/ ").strip(_TRIM)
        return None
