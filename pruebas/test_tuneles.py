"""
test_tuneles.py — compartir un puerto con Dev Tunnels (`ui/tuneles_cli.py` y `ui/tuneles.py`).

Sin red y sin la CLI de Microsoft: las órdenes se comprueban como texto y lo que imprime
`devtunnel` se simula con líneas escritas a mano (las del manual de Dev Tunnels).
"""
from __future__ import annotations

import json
import os
import queue
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtCore import QCoreApplication              # noqa: E402
from PySide6.QtGui import QGuiApplication                # noqa: E402

_app = QGuiApplication.instance() or QGuiApplication([])

from chimera.ui import tuneles                           # noqa: E402
from chimera.ui import tuneles_cli as T                  # noqa: E402

CONFIG = """[core]
\trepositoryformatversion = 0
[remote "gitlab"]
\turl = git@gitlab.com:yo/proyecto.git
[remote "origin"]
\turl = https://github.com/Losif24/chimera.git
\tfetch = +refs/heads/*:refs/remotes/origin/*
[branch "main"]
\tremote = origin
"""


class RepoDeGitHub(unittest.TestCase):
    def test_direcciones_de_github(self):
        casos = {
            "https://github.com/Losif24/chimera.git": "Losif24/chimera",
            "https://github.com/Losif24/chimera": "Losif24/chimera",
            "https://usuario:token@github.com/o/r.git": "o/r",
            "git@github.com:o/r.git": "o/r",
            "ssh://git@github.com/o/r.git": "o/r",
            "https://www.github.com/o/r/": "o/r",
            "https://github.com/o/mi.repo.git": "o/mi.repo",
        }
        for direccion, repo in casos.items():
            with self.subTest(direccion=direccion):
                self.assertEqual(T.repo_github(direccion), repo)

    def test_lo_que_no_es_de_github(self):
        for direccion in ("https://gitlab.com/o/r.git", "https://notgithub.com/o/r", "https://github.com/o",
                          "", "C:/repos/proyecto"):
            with self.subTest(direccion=direccion):
                self.assertIsNone(T.repo_github(direccion))

    def test_remotos_del_config(self):
        self.assertEqual(T.remotos_de(CONFIG), {"gitlab": "git@gitlab.com:yo/proyecto.git",
                                                "origin": "https://github.com/Losif24/chimera.git"})

    def test_del_proyecto_prefiere_origin_y_sube_por_las_carpetas(self):
        with tempfile.TemporaryDirectory() as base:
            raiz = Path(base)
            (raiz / ".git").mkdir()
            (raiz / ".git" / "config").write_text(CONFIG, encoding="utf-8")
            (raiz / "src" / "app").mkdir(parents=True)
            self.assertEqual(T.repo_de_carpeta(str(raiz / "src" / "app")), "Losif24/chimera")

    def test_otro_remoto_de_github_si_origin_no_lo_es(self):
        with tempfile.TemporaryDirectory() as base:
            raiz = Path(base)
            (raiz / ".git").mkdir()
            (raiz / ".git" / "config").write_text(
                '[remote "origin"]\n\turl = git@gitlab.com:o/r.git\n[remote "espejo"]\n\turl = https://github.com/o/r.git\n',
                encoding="utf-8")
            self.assertEqual(T.repo_de_carpeta(str(raiz)), "o/r")

    def test_un_enlace_gitdir_lee_el_config_del_repositorio_comun(self):
        with tempfile.TemporaryDirectory() as base:
            raiz = Path(base)
            principal = raiz / "principal"
            (principal / ".git" / "enlaces" / "w").mkdir(parents=True)
            (principal / ".git" / "config").write_text(CONFIG, encoding="utf-8")
            (principal / ".git" / "enlaces" / "w" / "commondir").write_text("../..\n", encoding="utf-8")
            hijo = raiz / "hijo"
            hijo.mkdir()
            (hijo / ".git").write_text(f"gitdir: {principal / '.git' / 'enlaces' / 'w'}\n", encoding="utf-8")
            self.assertEqual(T.repo_de_carpeta(str(hijo)), "Losif24/chimera")

    def test_sin_git_ni_remoto_no_hay_repo(self):
        with tempfile.TemporaryDirectory() as base:
            self.assertEqual(T.repo_de_carpeta(base), "")
            (Path(base) / ".git").mkdir()
            (Path(base) / ".git" / "config").write_text("[core]\n\tbare = false\n", encoding="utf-8")
            self.assertEqual(T.repo_de_carpeta(base), "")
        self.assertEqual(T.repo_de_carpeta(""), "")


class Ordenes(unittest.TestCase):
    def test_privado_es_lo_de_fabrica(self):
        self.assertEqual(T.argumentos_host(3000), ["host", "-p", "3000", "-l", "chimera"])

    def test_cualquiera_con_el_enlace(self):
        self.assertIn("--allow-anonymous", T.argumentos_host(3000, "publico"))

    def test_quien_tenga_acceso_al_repositorio(self):
        args = T.argumentos_host(5173, "repo", repo="Losif24/chimera", descripcion="Chimera · Losif24/chimera")
        self.assertEqual(args[args.index("--repo") + 1], "Losif24/chimera")
        self.assertEqual(args[args.index("-d") + 1], "Chimera · Losif24/chimera")
        self.assertNotIn("--allow-anonymous", args)

    def test_lo_que_no_se_puede_pedir(self):
        for malo in ({"puerto": 0}, {"puerto": 70000}, {"puerto": 80, "visibilidad": "todos"},
                     {"puerto": 80, "visibilidad": "repo"}):
            with self.subTest(malo=malo), self.assertRaises(ValueError):
                T.argumentos_host(**malo)

    def test_las_demas_ordenes(self):
        self.assertEqual(T.argumentos_login(), ["user", "login", "-g", "-d"])
        self.assertEqual(T.argumentos_sesion(), ["user", "show", "-j"])
        self.assertEqual(T.argumentos_borrar("quiet-sea-9k3f2lm.usw2"), ["delete", "quiet-sea-9k3f2lm.usw2", "-f"])


class LoQueImprime(unittest.TestCase):
    def test_sesion_cerrada(self):
        for salida in ('{\n  "status": "Not logged in"\n}', "Not logged in.", ""):
            with self.subTest(salida=salida):
                self.assertFalse(T.sesion_de(salida)["abierta"])

    def test_sesion_abierta(self):
        r = T.sesion_de('{"status": "Logged in", "provider": "GitHub", "username": "octocat"}')
        self.assertEqual((r["abierta"], r["usuario"], r["proveedor"]), (True, "octocat", "GitHub"))
        r = T.sesion_de("Logged in as octocat using GitHub.")
        self.assertEqual((r["abierta"], r["usuario"], r["proveedor"]), (True, "octocat", "GitHub"))

    def test_codigo_de_acceso(self):
        r = T.datos_de_login("To sign in, use a web browser to open the page https://github.com/login/device "
                             "and enter the code ABCD-1234 to authenticate.")
        self.assertEqual(r, {"url": "https://github.com/login/device", "codigo": "ABCD-1234"})
        r = T.datos_de_login("Open https://microsoft.com/devicelogin and enter the code ABC123XYZ.")
        self.assertEqual((r["url"], r["codigo"]), ("https://microsoft.com/devicelogin", "ABC123XYZ"))
        self.assertEqual(T.datos_de_login("Logging in with GitHub..."), {})

    def test_la_direccion_que_se_comparte(self):
        r = T.datos_de_host("Connect via browser: https://p2vk92g7.usw2.devtunnels.ms:3000, "
                            "https://p2vk92g7-3000.usw2.devtunnels.ms")
        self.assertEqual(r, {"url": "https://p2vk92g7-3000.usw2.devtunnels.ms"})
        r = T.datos_de_host("Inspect network activity: https://p2vk92g7-3000-inspect.usw2.devtunnels.ms")
        self.assertEqual(r, {"inspeccion": "https://p2vk92g7-3000-inspect.usw2.devtunnels.ms"})
        self.assertEqual(T.datos_de_host("Hosting port: 3000"), {})

    def test_listo_y_el_id_aun_con_colores(self):
        r = T.datos_de_host("\x1b[32mReady to accept connections for tunnel: quiet-sea-9k3f2lm.usw2\x1b[0m")
        self.assertEqual(r, {"listo": True, "id": "quiet-sea-9k3f2lm.usw2"})
        self.assertEqual(T.url_publica("quiet-sea-9k3f2lm.usw2", 3000), "https://quiet-sea-9k3f2lm-3000.usw2.devtunnels.ms")
        self.assertEqual(T.url_publica("sin-region", 3000), "")

    def test_un_error_se_recoge(self):
        r = T.datos_de_host("Unable to host tunnel: you are not logged in. Run 'devtunnel user login'.")
        self.assertIn("not logged in", r["error"])


# ── el objeto de QML, con una CLI de mentira ────────────────────────────────
def esperar(condicion, segundos: float = 3.0) -> bool:
    """Deja trabajar a los hilos y al bucle de eventos hasta que se cumpla `condicion`."""
    limite = time.monotonic() + segundos
    while time.monotonic() < limite:
        QCoreApplication.processEvents()
        if condicion():
            return True
        time.sleep(0.01)
    QCoreApplication.processEvents()
    return bool(condicion())


class FalsoProceso:
    """Lo que `Tuneles` ve de `devtunnel`: imprime sus líneas y, si `se_queda`, sigue hasta que se le mata."""

    def __init__(self, lineas=(), codigo: int = 0, se_queda: bool = False):
        self._cola: queue.Queue = queue.Queue()
        for linea in lineas:
            self._cola.put(linea + "\n")
        if not se_queda:
            self._cola.put(None)
        self.codigo, self.matado = codigo, False
        self.stdout = self._leer()

    def _leer(self):
        while (linea := self._cola.get()) is not None:
            yield linea

    def terminar(self, codigo: int = 0) -> None:
        self.codigo = codigo
        self._cola.put(None)

    def kill(self) -> None:
        self.matado = True
        self._cola.put(None)

    def wait(self) -> int:
        return -9 if self.matado else self.codigo


SESION_ABIERTA = '{"status": "Logged in", "provider": "GitHub", "username": "octocat"}'
SESION_CERRADA = '{"status": "Not logged in"}'
LISTO = ["Hosting port: 3000",
         "Connect via browser: https://quiet-sea-9k3f2lm.usw2.devtunnels.ms:3000, "
         "https://quiet-sea-9k3f2lm-3000.usw2.devtunnels.ms",
         "Ready to accept connections for tunnel: quiet-sea-9k3f2lm.usw2"]


class Banco(unittest.TestCase):
    """Un `Tuneles` cuya CLI es un `FalsoProceso`: nada sale a la red ni se abre ninguna ventana."""

    def setUp(self):
        self.cli = "devtunnel.exe"
        self.sesion = SESION_ABIERTA
        self.guion: list[FalsoProceso] = []
        self.lanzados: list[tuple[list[str], FalsoProceso]] = []
        self.borrados: list[tuple[str, str]] = []
        self.escuchan = {3000, 5173}
        self.navegador = mock.MagicMock()
        for parche in (mock.patch.object(tuneles, "ruta_cli", side_effect=lambda: self.cli),
                       mock.patch.object(tuneles, "_lanzar", side_effect=self._lanzar),
                       mock.patch.object(tuneles, "_correr", side_effect=lambda argv, espera=20.0: self.sesion),
                       mock.patch.object(tuneles, "_borrar_tunel", side_effect=lambda e, i: self.borrados.append((e, i))),
                       mock.patch.object(tuneles, "_escucha", side_effect=lambda p: p in self.escuchan),
                       mock.patch.object(tuneles, "QDesktopServices", self.navegador)):
            parche.start()
            self.addCleanup(parche.stop)
        self.t = tuneles.Tuneles()
        self.addCleanup(self._limpiar)

    def _lanzar(self, argv):
        proceso = self.guion.pop(0)
        self.lanzados.append((argv, proceso))
        return proceso

    def _limpiar(self):
        for _argv, proceso in self.lanzados:
            proceso.kill()
        for proceso in self.guion:
            proceso.kill()
        QCoreApplication.processEvents()

    def con_sesion(self):
        self.t.refrescar()
        self.assertTrue(esperar(lambda: self.t.sesion == "abierta"))

    def compartido(self, puerto=3000, visibilidad="privado", lineas=LISTO, **kw):
        self.guion.append(FalsoProceso(lineas, se_queda=True, **kw))
        self.t.compartir(puerto, visibilidad)
        self.assertTrue(esperar(lambda: self.t.lista and self.t.lista[-1]["estado"] == "activo"))
        return self.t.lista[-1]


class Sesion(Banco):
    def test_se_mira_la_sesion_al_abrir(self):
        self.assertEqual(self.t.sesion, "desconocida")
        self.con_sesion()
        self.assertEqual((self.t.usuario, self.t.proveedor), ("octocat", "GitHub"))

    def test_sin_la_cli_no_hay_nada_que_mirar(self):
        self.cli = ""
        self.t.refrescar()
        self.assertFalse(self.t.cliLista)
        self.assertEqual(self.t.sesion, "desconocida")

    def test_entrar_copia_el_codigo_y_abre_la_pagina(self):
        self.sesion = SESION_CERRADA
        self.guion.append(FalsoProceso(["Logging in with GitHub...",
                                        "To sign in, use a web browser to open the page https://github.com/login/device "
                                        "and enter the code ABCD-1234 to authenticate."], se_queda=True))
        self.t.iniciarSesion()
        self.assertTrue(esperar(lambda: self.t.codigoLogin == "ABCD-1234"))
        self.assertEqual((self.t.sesion, self.t.urlLogin), ("entrando", "https://github.com/login/device"))
        self.assertEqual(self.lanzados[0][0], ["devtunnel.exe", "user", "login", "-g", "-d"])
        self.assertEqual(QGuiApplication.clipboard().text(), "ABCD-1234")
        self.assertEqual(self.navegador.openUrl.call_args.args[0].toString(), "https://github.com/login/device")
        self.assertEqual(self.t.registroLogin[0], "Logging in with GitHub...")
        # El usuario autoriza: la CLI termina bien y se comprueba quién entró.
        self.sesion = SESION_ABIERTA
        self.lanzados[0][1].terminar(0)
        self.assertTrue(esperar(lambda: self.t.sesion == "abierta"))
        self.assertEqual((self.t.usuario, self.t.codigoLogin), ("octocat", ""))

    def test_cancelar_no_deja_un_error(self):
        self.sesion = SESION_CERRADA
        self.guion.append(FalsoProceso(["Logging in with GitHub..."], se_queda=True))
        self.t.iniciarSesion()
        self.assertTrue(esperar(lambda: self.t.registroLogin))
        self.t.cancelarSesion()
        self.assertTrue(esperar(lambda: self.t.sesion == "cerrada"))
        self.assertTrue(self.lanzados[0][1].matado)
        self.assertEqual(self.t.mensaje, "")

    def test_si_la_cli_falla_al_entrar_se_dice(self):
        self.sesion = SESION_CERRADA
        self.guion.append(FalsoProceso(["Login failed: the code expired."], codigo=1))
        self.t.iniciarSesion()
        self.assertTrue(esperar(lambda: self.t.mensaje))
        self.assertEqual(self.t.sesion, "cerrada")
        self.assertIn("code expired", self.t.mensaje)


class Compartir(Banco):
    def test_privado_por_defecto_y_con_su_enlace(self):
        self.con_sesion()
        tunel = self.compartido()
        self.assertEqual(self.lanzados[0][0], ["devtunnel.exe", "host", "-p", "3000", "-l", "chimera", "-d", "Chimera"])
        self.assertEqual((tunel["puerto"], tunel["visibilidad"], tunel["id"]), (3000, "privado", "quiet-sea-9k3f2lm.usw2"))
        self.assertEqual(tunel["url"], "https://quiet-sea-9k3f2lm-3000.usw2.devtunnels.ms")

    def test_el_enlace_sale_del_id_si_la_cli_no_lo_imprime(self):
        self.con_sesion()
        tunel = self.compartido(lineas=["Ready to accept connections for tunnel: quiet-sea-9k3f2lm.usw2"])
        self.assertEqual(tunel["url"], "https://quiet-sea-9k3f2lm-3000.usw2.devtunnels.ms")

    def test_con_el_repositorio_de_github_del_proyecto(self):
        with tempfile.TemporaryDirectory() as base:
            (Path(base) / ".git").mkdir()
            (Path(base) / ".git" / "config").write_text(CONFIG, encoding="utf-8")
            self.t.carpeta = base
        self.assertEqual(self.t.repo, "Losif24/chimera")
        self.con_sesion()
        tunel = self.compartido(5173, "repo")
        argv = self.lanzados[0][0]
        self.assertEqual(argv[argv.index("--repo") + 1], "Losif24/chimera")
        self.assertEqual(argv[argv.index("-d") + 1], "Chimera · Losif24/chimera")
        self.assertEqual(tunel["repo"], "Losif24/chimera")

    def test_cualquiera_con_el_enlace(self):
        self.con_sesion()
        self.compartido(visibilidad="publico")
        self.assertIn("--allow-anonymous", self.lanzados[0][0])

    def test_sin_remoto_de_github_no_se_comparte_por_repositorio(self):
        self.con_sesion()
        self.t.compartir(3000, "repo")
        self.assertEqual(self.lanzados, [])
        self.assertIn("GitHub", self.t.mensaje)

    def test_hay_que_entrar_antes(self):
        self.t.compartir(3000, "privado")
        self.assertEqual(self.lanzados, [])
        self.assertIn("Entra primero", self.t.mensaje)

    def test_sin_la_cli_se_pide_instalarla(self):
        self.cli = ""
        self.t.refrescar()
        self.t.compartir(3000, "privado")
        self.assertEqual(self.lanzados, [])
        self.assertIn("instalar", self.t.mensaje)

    def test_pedir_lo_mismo_dos_veces_no_abre_otro_tunel(self):
        self.con_sesion()
        self.compartido()
        self.t.compartir(3000, "privado")
        self.assertEqual(len(self.lanzados), 1)

    def test_otra_visibilidad_cierra_el_viejo_y_abre_otro(self):
        self.con_sesion()
        self.compartido()
        self.guion.append(FalsoProceso(LISTO, se_queda=True))
        self.t.compartir(3000, "publico")
        self.assertTrue(esperar(lambda: len(self.t.lista) == 1 and self.t.lista[0]["visibilidad"] == "publico"))
        self.assertTrue(self.lanzados[0][1].matado)
        self.assertEqual(self.borrados, [("devtunnel.exe", "quiet-sea-9k3f2lm.usw2")])

    def test_un_puerto_vacio_se_avisa_pero_se_comparte(self):
        self.con_sesion()
        self.escuchan.clear()
        self.compartido()
        self.assertTrue(esperar(lambda: "nada escuchando" in self.t.mensaje))

    def test_detener_mata_la_cli_y_borra_el_tunel(self):
        self.con_sesion()
        tunel = self.compartido()
        self.t.detener(tunel["clave"])
        self.assertTrue(esperar(lambda: not self.t.lista))
        self.assertTrue(self.lanzados[0][1].matado)
        self.assertEqual(self.borrados, [("devtunnel.exe", "quiet-sea-9k3f2lm.usw2")])

    def test_cerrar_la_ventana_detiene_todo(self):
        self.con_sesion()
        self.compartido(3000)
        self.compartido(5173)
        self.t.detenerTodo()
        self.assertTrue(esperar(lambda: not self.t.lista))
        self.assertTrue(all(p.matado for _a, p in self.lanzados))

    def test_si_se_cierra_codigo_se_mata_lo_compartido(self):
        self.con_sesion()
        self.compartido()
        with mock.patch.object(tuneles.subprocess, "Popen") as borrar:
            self.t._al_salir()
        self.assertTrue(self.lanzados[0][1].matado)
        self.assertEqual(borrar.call_args.args[0], ["devtunnel.exe", "delete", "quiet-sea-9k3f2lm.usw2", "-f"])

    def test_si_la_cli_se_cae_se_explica(self):
        self.con_sesion()
        self.guion.append(FalsoProceso(["Microsoft Dev Tunnels", "Unable to host tunnel: you must be logged in."],
                                       codigo=1))
        self.t.compartir(3000, "privado")
        self.assertTrue(esperar(lambda: self.t.lista and self.t.lista[0]["estado"] == "error"))
        self.assertIn("logged in", self.t.lista[0]["error"])
        self.assertEqual(self.t.sesion, "cerrada")             # decía que no había sesión: se pide entrar otra vez

    def test_un_tunel_caido_se_puede_quitar_de_la_lista(self):
        self.con_sesion()
        self.guion.append(FalsoProceso(["boom"], codigo=2))
        self.t.compartir(3000, "privado")
        self.assertTrue(esperar(lambda: self.t.lista and self.t.lista[0]["estado"] == "error"))
        self.t.detener(self.t.lista[0]["clave"])
        self.assertTrue(esperar(lambda: not self.t.lista))

    def test_la_cuenta_solo_incluye_lo_que_sigue_compartido(self):
        self.con_sesion()
        self.assertEqual(self.t.activos, 0)
        primero = self.compartido(3000)
        self.compartido(5173)
        self.assertEqual(self.t.activos, 2)
        self.guion.append(FalsoProceso(["boom"], codigo=2))
        self.t.compartir(4000, "privado")
        self.assertTrue(esperar(lambda: any(e["estado"] == "error" for e in self.t.lista)))
        self.assertEqual(self.t.activos, 2)                    # el caído no cuenta
        self.t.detener(primero["clave"])
        self.assertTrue(esperar(lambda: self.t.activos == 1))


class Instalar(Banco):
    def test_se_baja_y_queda_lista(self):
        self.cli = ""
        self.t.refrescar()
        avances = []
        self.t.cambiado.connect(lambda: avances.append(self.t.progreso))

        def bajar(destino, avance=None, url=""):
            self.cli = "devtunnel.exe"
            avance(40)
            avance(100)

        with mock.patch.object(tuneles, "bajar_cli", side_effect=bajar):
            self.t.instalar()
            self.assertTrue(esperar(lambda: self.t.cliLista and not self.t.instalando))
        self.assertIn(100, avances)

    def test_si_no_se_puede_bajar_se_dice_por_que(self):
        self.cli = ""
        self.t.refrescar()
        with mock.patch.object(tuneles, "bajar_cli", side_effect=OSError("sin red")):
            self.t.instalar()
            self.assertTrue(esperar(lambda: self.t.mensaje))
        self.assertFalse(self.t.instalando)
        self.assertIn("sin red", self.t.mensaje)
        self.assertFalse(self.t.cliLista)


class PuertosDeLaTerminal(Banco):
    def test_un_puerto_que_contesta_se_ofrece(self):
        vistos = []
        self.t.escuchando.connect(lambda p, u: vistos.append((p, u)))
        self.t.vigilar(3000, "http://localhost:3000/")
        self.assertTrue(esperar(lambda: vistos))
        self.assertEqual(vistos, [(3000, "http://localhost:3000/")])

    def test_uno_que_nunca_contesta_se_olvida_sin_avisar(self):
        vistos = []
        self.t.escuchando.connect(lambda p, u: vistos.append(p))
        self.t.INTENTOS_PUERTO = 2
        with mock.patch.object(tuneles.time, "sleep"):
            self.t.vigilar(9999, "http://localhost:9999/")
            self.assertTrue(esperar(lambda: 9999 not in self.t._vigilados))
        self.assertEqual(vistos, [])

    def test_sondear_dice_cuales_contestan(self):
        respuestas = []
        self.t.sondeado.connect(lambda p, ok: respuestas.append((p, ok)))
        self.t.sondear([3000, 9999])
        self.assertTrue(esperar(lambda: len(respuestas) == 2))
        self.assertEqual(sorted(respuestas), [(3000, True), (9999, False)])


class RutaDeLaCli(unittest.TestCase):
    NOMBRE = "devtunnel.exe" if os.name == "nt" else "devtunnel"

    def ruta(self, path: str, propia: Path) -> str:
        with mock.patch.dict(os.environ, {"PATH": path}), mock.patch.object(tuneles, "carpeta_cli", return_value=propia):
            return tuneles.ruta_cli()

    def test_la_del_path_gana_a_la_que_bajo_chimera(self):
        with tempfile.TemporaryDirectory() as ajena, tempfile.TemporaryDirectory() as propia:
            for carpeta in (ajena, propia):
                (Path(carpeta) / self.NOMBRE).write_bytes(b"MZ")
            path = os.pathsep.join(["", str(Path(ajena) / "no_existe"), f'"{ajena}"'])    # vacío, roto y entre comillas
            self.assertEqual(self.ruta(path, Path(propia)), os.path.join(ajena, self.NOMBRE))

    def test_sin_nada_en_el_path_se_usa_la_que_bajo_chimera(self):
        with tempfile.TemporaryDirectory() as propia:
            (Path(propia) / self.NOMBRE).write_bytes(b"MZ")
            self.assertEqual(self.ruta("", Path(propia)), str(Path(propia) / self.NOMBRE))

    def test_si_no_esta_en_ninguna_parte_no_hay_ruta(self):
        with tempfile.TemporaryDirectory() as vacia:
            self.assertEqual(self.ruta(vacia, Path(vacia) / "herramientas"), "")

    def test_una_carpeta_con_ese_nombre_no_es_la_cli(self):
        with tempfile.TemporaryDirectory() as ajena:
            (Path(ajena) / self.NOMBRE).mkdir()
            self.assertEqual(self.ruta(ajena, Path(ajena) / "herramientas"), "")


class BajarLaCli(unittest.TestCase):
    def test_lo_que_no_es_la_cli_de_microsoft_se_borra(self):
        class Respuesta:
            headers = {"Content-Length": "6000000"}
            def __init__(self): self._n = 0
            def read(self, n):
                if self._n >= 6_000_000: return b""
                self._n += n
                return b"MZ" + b"\0" * (n - 2)
            def __enter__(self): return self
            def __exit__(self, *a): return False

        with tempfile.TemporaryDirectory() as base:
            destino = Path(base) / "devtunnel.exe"
            with mock.patch.object(tuneles.urllib.request, "urlopen", return_value=Respuesta()), \
                    mock.patch.object(tuneles, "_firmada_por_microsoft", return_value=False):
                with self.assertRaises(OSError):
                    tuneles.bajar_cli(destino)
            self.assertEqual(list(Path(base).iterdir()), [])

    def test_con_firma_de_microsoft_queda_instalada(self):
        class Respuesta:
            headers = {"Content-Length": "6000000"}
            def __init__(self): self._n = 0
            def read(self, n):
                if self._n >= 6_000_000: return b""
                self._n += n
                return b"MZ" + b"\0" * (n - 2)
            def __enter__(self): return self
            def __exit__(self, *a): return False

        avances = []
        with tempfile.TemporaryDirectory() as base:
            destino = Path(base) / "herramientas" / "devtunnel.exe"
            with mock.patch.object(tuneles.urllib.request, "urlopen", return_value=Respuesta()), \
                    mock.patch.object(tuneles, "_firmada_por_microsoft", return_value=True):
                tuneles.bajar_cli(destino, avances.append)
            self.assertTrue(destino.is_file())
            self.assertEqual([p.name for p in destino.parent.iterdir()], ["devtunnel.exe"])
        self.assertEqual(avances[-1], 100)


if __name__ == "__main__":
    unittest.main()
