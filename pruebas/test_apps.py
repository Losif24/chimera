"""
test_apps.py — cada app de `apps.py`, dada de alta en TODOS los sitios que la necesitan.

El registro lo leen el .exe, las tuberías, las ventanas, el .spec y `publicar`;
lo que no puede leerlo —el instalador de Inno y las fichas del launcher— se
comprueba aquí. Una app nueva a medio dar de alta tiene que fallar en las
pruebas, no al instalarla.
"""
from __future__ import annotations

import unittest
from pathlib import Path

from chimera import apps, entrega_rapida
from chimera.cli import commands  # noqa: F401  (registra los comandos)
from chimera.cli.command import REGISTRY

RAIZ = Path(__file__).resolve().parents[1]


class Registro(unittest.TestCase):
    def test_nada_se_repite(self):
        for campo in ("rol", "comando", "exe", "alias", "titulo", "nombre", "icono", "imagen", "qml", "aumid"):
            valores = [getattr(app, campo).lower() for app in apps.APPS]
            self.assertEqual(len(valores), len(set(valores)), f"«{campo}» repetido: {valores}")

    def test_sus_archivos_existen(self):
        for app in apps.APPS:
            with self.subTest(app=app.rol):
                self.assertTrue((RAIZ / "ui" / "qml" / app.qml).is_file(), app.qml)
                self.assertTrue((RAIZ / "icon" / app.icono).is_file(), app.icono)
                self.assertTrue((RAIZ / "icon" / app.imagen).is_file(), app.imagen)

    def test_el_nombre_del_exe_decide_la_app(self):
        for app in apps.APPS:
            with self.subTest(app=app.rol):
                self.assertIs(apps.por_exe(app.exe), app)
                self.assertIs(apps.por_exe(app.exe.lower()), app)
                self.assertIs(apps.por_exe(app.alias.upper()), app)
        self.assertIsNone(apps.por_exe("python"))

    def test_el_launcher_no_se_abre_a_si_mismo(self):
        self.assertIn("launcher", apps.POR_ROL)
        self.assertNotIn("launcher", apps.VENTANAS)
        self.assertEqual(len(apps.VENTANAS), len(apps.APPS) - 1)


class DadaDeAlta(unittest.TestCase):
    def test_el_encargo_rapido_la_conoce(self):
        for app in apps.APPS:
            self.assertEqual(entrega_rapida.ROLES.get(app.comando), app.rol, app.comando)

    def test_tiene_su_comando(self):
        for app in apps.APPS:
            with self.subTest(app=app.rol):
                orden = REGISTRY.commands.get(app.comando)
                self.assertIsNotNone(orden, f"falta el comando «{app.comando}» en cli/commands.py")
                self.assertEqual(getattr(orden, "role", None), app.rol)

    def test_el_instalador_la_instala(self):
        iss = (RAIZ / "installer" / "chimera.iss").read_text(encoding="utf-8-sig")
        for app in apps.APPS:
            exe = app.exe + ".exe"
            with self.subTest(app=app.rol):
                # La copia con nombre corto (el nombre del .exe decide la ventana).
                self.assertIn(f'Source: "dist\\Chimera\\{exe}"; DestDir: "{{app}}"; DestName: "{app.alias}.exe"', iss)
                # Su acceso en el menú Inicio, con el mismo ID de la barra de tareas que pone `app.run`.
                self.assertIn(f'Name: "{{autoprograms}}\\{app.titulo}"; Filename: "{{app}}\\{exe}"; '
                              f'AppUserModelID: "{app.aumid}"', iss)
                # El alias en Win+R.
                self.assertIn(f'App Paths\\{app.alias}.exe"; ValueType: string; ValueName: ""; '
                              f'ValueData: "{{app}}\\{app.alias}.exe"', iss)

    def test_el_spec_saca_los_exe_del_registro(self):
        spec = (RAIZ / "packaging" / "chimera.spec").read_text(encoding="utf-8")
        self.assertIn('"apps.py"', spec)
        self.assertIn("for app in APPS", spec)
        for app in apps.APPS:
            self.assertNotIn(f'_exe("{app.exe}"', spec, "un .exe escrito a mano en el .spec")

    def test_el_launcher_tiene_su_ficha(self):
        qml = (RAIZ / "ui" / "qml" / "LauncherApp.qml").read_text(encoding="utf-8")
        inicio = qml.index("readonly property var apps:")
        fichas = qml[inicio:qml.index("\n    })", inicio)]
        for rol in apps.VENTANAS:
            self.assertIn(f'id: "{rol}"', fichas, f"falta la ficha de «{rol}» en LauncherApp.qml")


if __name__ == "__main__":
    unittest.main()
