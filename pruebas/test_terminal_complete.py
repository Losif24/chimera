"""
test_terminal_complete.py — lo que completa la terminal detrás de cada comando.

Carpetas temporales con un proyecto, un `.git` fabricado a mano y un
`package.json`: nada de la máquina del usuario (el registro y las carpetas
recientes se desvían a una carpeta propia).
"""
from __future__ import annotations

import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from chimera.core.store import registry
from chimera.ui import terminal, terminal_complete as tc

from .util import escribir

ARBOL = {
    "main.py": "", "app.js": "", "notas.md": "",
    "servicios/pedidos/crear.py": "", "servicios/pagos/cobrar.py": "",
    "modelos/usuario.py": "", "api/v1/rutas.py": "", "Mi Carpeta/leeme.txt": "",
    "pkg/__init__.py": "", "pkg/util.py": "", "node_modules/x/index.js": "",
    "requirements.txt": "", "requirements-dev.txt": "",
    "package.json": '{"scripts": {"dev": "vite", "build": "vite build"}}',
    ".git/HEAD": "ref: refs/heads/main\n", ".git/refs/heads/main": "x", ".git/refs/heads/feature/login": "x",
    ".git/refs/remotes/origin/develop": "x",
}


class Completar(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="chimera_completar_"))
        self.raiz = escribir(self.base / "tienda", ARBOL)
        self.home = self.base / "home"
        self._parches = [mock.patch.object(tc, "_DIRS_FILE", self.home / "terminal_dirs.json"),
                         mock.patch.object(registry, "REGISTRY_FILE", self.home / "proyectos.json")]
        for p in self._parches:
            p.start()
        tc._CACHE.clear()

    def tearDown(self) -> None:
        for p in self._parches:
            p.stop()
        shutil.rmtree(self.base, ignore_errors=True)

    def comandos(self, linea: str, cwd: Path | None = None, shell: str = "pwsh", **extra) -> list[str]:
        return [s["command"] for s in tc.completar(linea, str(cwd or self.raiz), str(self.raiz), shell, **extra)]

    # ── cd ──────────────────────────────────────────────────────────────────
    def test_cd_ofrece_subir_y_las_subcarpetas_sin_ruido(self):
        comandos = self.comandos("cd ", limite=20)
        self.assertEqual(comandos[:2], ["cd ..", "cd ..\\.."])
        for carpeta in ("api\\", "modelos\\", "pkg\\", "servicios\\", '"Mi Carpeta\\"'):
            self.assertIn(f"cd {carpeta}", comandos)
        self.assertFalse(any("node_modules" in c or ".git" in c for c in comandos))

    def test_cd_sin_espacio_ya_propone_y_busca_aproximado(self):
        self.assertIn("cd servicios\\", self.comandos("cd"))
        self.assertEqual(self.comandos("cd srv")[0], "cd servicios\\")

    def test_cd_entra_carpeta_a_carpeta_y_marca_lo_que_coincide(self):
        sugerencias = tc.completar("cd servicios\\pe", str(self.raiz), str(self.raiz))
        self.assertEqual(sugerencias[0]["command"], "cd servicios\\pedidos\\")
        self.assertTrue(sugerencias[0]["follow"])
        etiqueta, (a, b) = sugerencias[0]["label"], sugerencias[0]["marks"][0]
        self.assertEqual(etiqueta[a:b], "pe")

    def test_cd_encuentra_carpetas_hondas_del_proyecto(self):
        self.assertIn("cd servicios\\pedidos", self.comandos("cd pedi"))

    def test_desde_una_subcarpeta_la_raiz_y_la_del_editor(self):
        dentro = self.raiz / "servicios" / "pedidos"
        sugerencias = tc.completar("cd ", str(dentro), str(self.raiz), carpeta_editor=str(self.raiz / "modelos"))
        detalles = {s["command"]: s["detail"] for s in sugerencias}
        self.assertIn("raíz del proyecto", detalles["cd ..\\.."])
        self.assertIn("cd ..\\..\\modelos", detalles)

    def test_recientes(self):
        tc.apuntar_carpeta(str(self.raiz), str(self.raiz / "api" / "v1"))
        tc.apuntar_carpeta(str(self.raiz), str(self.raiz / "modelos"))
        self.assertEqual(tc.recientes(str(self.raiz))[0], str(self.raiz / "modelos"))
        sugerencias = tc.completar("cd ", str(self.raiz / "servicios"), str(self.raiz), limite=20)
        self.assertIn("recent", {s["kind"] for s in sugerencias})

    def test_separador_y_unidad_segun_la_shell(self):
        self.assertIn("cd v1/", self.comandos("cd ", self.raiz / "api", "Git Bash"))
        self.assertIn("cd v1\\", self.comandos("cd ", self.raiz / "api", "cmd"))

    # ── argumentos ──────────────────────────────────────────────────────────
    def test_git_subcomandos_y_ramas(self):
        self.assertEqual(self.comandos("git che")[0], "git checkout")
        ramas = tc.completar("git checkout ", str(self.raiz), str(self.raiz))
        # Locales, luego remotas, y la actual al final: cambiarse a ella no hace nada.
        self.assertEqual([r["command"] for r in ramas],
                         ["git checkout feature/login", "git checkout origin/develop", "git checkout main"])
        self.assertEqual(ramas[-1]["detail"], "rama actual")
        self.assertEqual(self.comandos("git switch log"), ["git switch feature/login"])

    def test_npm_scripts(self):
        self.assertEqual(self.comandos("npm run "), ["npm run dev", "npm run build"])
        self.assertEqual(self.comandos("npm run bu"), ["npm run build"])
        self.assertIn("npm run", self.comandos("npm r"))

    def test_python_modulos_y_archivos(self):
        modulos = self.comandos("python -m ")
        self.assertIn("python -m pkg", modulos)
        self.assertIn("python -m unittest", modulos)
        self.assertEqual(self.comandos("python -m pkg."), ["python -m pkg.util"])
        self.assertEqual(self.comandos("python ma")[0], "python main.py")
        self.assertNotIn("python app.js", self.comandos("python a"))
        self.assertIn("node app.js", self.comandos("node "))
        self.assertEqual(self.comandos("pip install -r req")[:2],
                         ["pip install -r requirements.txt", "pip install -r requirements-dev.txt"])

    def test_ch_code_propone_proyectos_de_la_biblioteca(self):
        registry.REGISTRY_FILE.parent.mkdir(parents=True, exist_ok=True)
        with mock.patch.object(registry, "STORE", self.home / "proyectos"):
            registry.register(self.raiz, "TradingTuff", files=1, lines=1, languages=[])
        sugerencias = tc.completar("ch-code tra", str(self.raiz), str(self.raiz))
        self.assertEqual((sugerencias[0]["command"], sugerencias[0]["kind"]), ("ch-code TradingTuff", "project"))

    def test_lo_desconocido_no_propone_nada(self):
        self.assertEqual(self.comandos("echo hola "), [])
        self.assertEqual(self.comandos(""), [])
        self.assertEqual(tc.completar("cd ", str(self.base / "no_existe")), [])

    # ── la primera palabra, las opciones y lo demás ─────────────────────────
    def _catalogo_fijo(self) -> None:
        """Sin el PATH ni el perfil de esta máquina: git y python, y lo que trae cada shell."""
        from chimera.ui import terminal_comandos as tcmd
        tcmd._CATALOGOS.clear()
        self.addCleanup(tcmd._CATALOGOS.clear)
        programas = {"git": ("git", r"C:\Git\cmd"), "python": ("python", r"C:\Python")}
        for p in (mock.patch.object(tcmd, "programas", lambda estilo: programas),
                  mock.patch.object(tcmd, "sondeados", lambda sid: None),
                  mock.patch("chimera.ui.terminal_suggest.first_words", lambda raiz: {})):
            p.start()
            self.addCleanup(p.stop)

    def limpios(self, linea: str, shell: str = "pwsh") -> list[str]:
        return [c.rstrip() for c in self.comandos(linea, shell=shell)]

    def test_primera_palabra_comandos_cmdlets_y_programas(self):
        self._catalogo_fijo()
        self.assertEqual(self.limpios("gi")[0], "git")
        self.assertEqual(self.limpios("Get-Ch")[0], "Get-ChildItem")
        self.assertIn("dir", self.limpios("di", "cmd"))
        self.assertNotIn("Get-ChildItem", self.limpios("Get-Ch", "cmd"))

    def test_opciones_del_comando(self):
        self._catalogo_fijo()
        self.assertIn("git commit --amend", self.limpios("git commit --am"))
        self.assertTrue(any(c.startswith("dir /s") for c in self.limpios("dir /", "cmd")))
        self.assertTrue(any(c.startswith("ls -l") for c in self.limpios("ls -", "bash")))

    def test_tras_una_tuberia_completa_el_ultimo_comando(self):
        self._catalogo_fijo()
        sugerencias = self.limpios("git status | Select-O")
        self.assertIn("git status | Select-Object", sugerencias)
        self.assertTrue(all(c.startswith("git status | ") for c in sugerencias))
        self.assertIn("git status 2>&1 | Select-Object", self.limpios("git status 2>&1 | Select-O"))

    def test_git_push_remotos_y_stash(self):
        (self.raiz / ".git" / "config").write_text('[remote "origin"]\n\turl = x\n', encoding="utf-8")
        self.assertEqual(self.limpios("git push ")[0], "git push origin")
        stash = self.limpios("git stash p")
        self.assertIn("git stash pop", stash)
        self.assertIn("git stash push", stash)

    def test_lo_demas_cae_en_los_archivos(self):
        self.assertIn("type notas.md", self.limpios("type no"))
        self.assertEqual(self.comandos("echo hola "), [])

    def test_puntuar(self):
        self.assertGreater(tc.puntuar("ser", "servicios")[0], tc.puntuar("vic", "servicios")[0])
        self.assertGreater(tc.puntuar("vic", "servicios")[0], tc.puntuar("svc", "servicios")[0])
        self.assertIsNone(tc.puntuar("xyz", "servicios"))


def _script_de_powershell(caso: unittest.TestCase, shell_argv: list[str]) -> str:
    """El .ps1 que carga PowerShell, escrito en una carpeta temporal y no en la de Chimera.
    Nada de `-EncodedCommand` ni `Bypass`: Defender los toma por un troyano."""
    carpeta = Path(tempfile.mkdtemp(prefix="chimera_pwsh_"))
    caso.addCleanup(shutil.rmtree, carpeta, ignore_errors=True)
    with mock.patch.object(terminal, "_carpeta_scripts", return_value=carpeta):
        argv = terminal._entorno_carpeta(list(shell_argv), {})
    ruta = carpeta / "integracion.ps1"
    caso.assertEqual(argv, [*shell_argv, "-NoExit", "-ExecutionPolicy", "RemoteSigned",
                            "-Command", f". '{ruta}'"])
    caso.assertNotIn("-EncodedCommand", argv)
    return ruta.read_text(encoding="utf-8-sig")


class AvisoDeCarpeta(unittest.TestCase):
    """Cada shell avisa de su carpeta con OSC 9;9 (lo lee `TerminalCore.js`)."""

    def test_powershell_con_script_en_archivo_y_marcas_de_comando(self):
        script = _script_de_powershell(self, ["C:/x/pwsh.exe", "-NoLogo"])
        self.assertIn("LocationChangedAction", script)
        self.assertIn("]9;9;", script)
        # Inicio y fin de cada comando; `$?` se lee antes que nada y se repone para el prompt de siempre.
        for marca in ("]133;A", "]133;B", "]133;D;$codigo"):
            self.assertIn(marca, script)
        cuerpo = script.split("function global:prompt {", 1)[1]
        self.assertTrue(cuerpo.lstrip().startswith("$fallo = [int]!$global:?"))
        self.assertIn('Write-Error "fallo" -ErrorAction Ignore', cuerpo)
        # Los colores del editor sólo si PSReadLine sigue con los de fábrica.
        self.assertIn('$o.CommandColor -eq "$e[93m"', script)

    def test_cmd_y_bash_por_el_entorno(self):
        env = {"PROMPT": "$P$S$G"}
        self.assertEqual(terminal._entorno_carpeta(["cmd.exe"], env), ["cmd.exe"])
        self.assertEqual(env["PROMPT"], "$E]133;D$E\\$E]133;A$E\\$E]9;9;$P$E\\$P$S$G$E]133;B$E\\")
        env = {"PROMPT_COMMAND": "history -a"}
        terminal._entorno_carpeta(["C:/Git/bin/bash.exe", "--login", "-i"], env)
        self.assertTrue(env["PROMPT_COMMAND"].startswith("__ch_s=$?;"))
        self.assertIn("133;D;%s", env["PROMPT_COMMAND"])
        self.assertIn("133;B", env["PROMPT_COMMAND"])
        self.assertIn("9;9;%s", env["PROMPT_COMMAND"])
        self.assertTrue(env["PROMPT_COMMAND"].endswith("; history -a"))


class EjecutarDesdeLaCarpeta(unittest.TestCase):
    """`run_release.bat` a secas, sin el `.\\` que exige PowerShell."""

    def test_cmd_no_hereda_que_se_ignore_la_carpeta(self):
        env = {"NoDefaultCurrentDirectoryInExePath": "1"}
        terminal._entorno_carpeta(["cmd.exe"], env)
        self.assertNotIn("NoDefaultCurrentDirectoryInExePath", env)

    @unittest.skipUnless(shutil.which("pwsh.exe"), "hace falta PowerShell 7")
    def test_powershell_ejecuta_lo_de_la_carpeta_sin_tapar_lo_demas(self):
        script = _script_de_powershell(self, ["pwsh.exe"])
        base = Path(tempfile.mkdtemp(prefix="chimera_desde_aqui_"))
        self.addCleanup(shutil.rmtree, base, ignore_errors=True)
        escribir(base / "con espacio", {"run_release.bat": "@echo off\necho BAT %*\nexit /b 3\n",
                                         "guion.ps1": 'Write-Output "PS1 $args"\n'})
        lineas = ['run_release.bat uno "dos tres"', '"salida $LASTEXITCODE"', "run_release cuatro",
                  "guion a b", "& { run_release.bat interno }", "no_existe_nada"]
        hecho = subprocess.run(["pwsh.exe", "-NoProfile", "-NonInteractive", "-Command",
                                script + "\n" + "\n".join(lineas)],
                               cwd=base / "con espacio", capture_output=True, text=True, encoding="utf-8")
        self.assertIn('BAT uno "dos tres"', hecho.stdout)
        self.assertIn("salida 3", hecho.stdout)
        self.assertIn("BAT cuatro", hecho.stdout)
        self.assertIn("PS1 a b", hecho.stdout)
        # Dentro de un bloque (lo que haría un script) sigue como en PowerShell: no se encuentra.
        self.assertNotIn("BAT interno", hecho.stdout)
        self.assertIn("no_existe_nada", hecho.stderr)


if __name__ == "__main__":
    unittest.main()
