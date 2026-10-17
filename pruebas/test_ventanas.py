"""
test_ventanas.py — las tres ventanas cargadas y funcionando de verdad.

El resto de las pruebas no carga QML: una errata en un .qml o un enlace roto
entre el launcher, CODE y ANÁLISIS pasaba todas y sólo se veía al abrir el
programa. Cada escenario vive en `_ventanas.py` y corre en su propio proceso,
con datos en una carpeta temporal.

`CHIMERA_PRUEBAS_RAPIDAS=1` salta los dos lentos (procesos reales y GPU).
"""
from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

PAQUETE = Path(__file__).resolve().parents[1]
RAPIDAS = bool(os.environ.get("CHIMERA_PRUEBAS_RAPIDAS"))


def escenario(nombre: str, plataforma: str | None = "offscreen", timeout: int = 240) -> dict:
    home = Path(tempfile.mkdtemp(prefix=f"chimera_{nombre}_"))
    salida = home / "resultado.json"
    # Sin CODE de reserva salvo en el escenario que lo prueba (lo quita él).
    env = {**os.environ, "CHIMERA_HOME": str(home), "CHIMERA_SIN_RED": "1", "CHIMERA_SIN_RESERVA": "1",
           "PYTHONIOENCODING": "utf-8"}
    env.pop("QT_QPA_PLATFORM", None)
    if plataforma:
        env["QT_QPA_PLATFORM"] = plataforma
    try:
        r = subprocess.run([sys.executable, "-m", f"{PAQUETE.name}.pruebas._ventanas", nombre, str(salida)],
                           cwd=PAQUETE.parent, env=env, capture_output=True, text=True,
                           encoding="utf-8", errors="replace", timeout=timeout)
        if not salida.exists():
            raise AssertionError(f"El escenario «{nombre}» no dejó resultado:\n{r.stdout[-1500:]}\n{r.stderr[-1500:]}")
        return json.loads(salida.read_text(encoding="utf-8"))
    finally:
        shutil.rmtree(home, ignore_errors=True)


class Ventanas(unittest.TestCase):
    def _revisar(self, resultado: dict) -> None:
        fallidos = [f"{nombre}  ({detalle})" if detalle else nombre
                    for nombre, ok, detalle in resultado["checks"] if not ok]
        self.assertTrue(resultado["checks"], "el escenario no comprobó nada")
        self.assertEqual(fallidos, [], "\n".join(fallidos))
        self.assertEqual(resultado["avisos"], [], "\n".join(resultado["avisos"][:10]))

    def test_las_tres_ventanas_cargan_sin_avisos(self):
        self._revisar(escenario("carga"))

    def test_editor_plegar_cursores_git_y_reemplazar(self):
        self._revisar(escenario("editor"))

    def test_ejecutar_y_depurar_un_ejercicio_de_python(self):
        self._revisar(escenario("ejecutar"))

    def test_editor_dividido_en_dos_mitades(self):
        self._revisar(escenario("dividir"))

    def test_ir_a_la_linea_y_ajuste_de_linea(self):
        self._revisar(escenario("ajuste"))

    def test_compilar_y_ejecutar_un_proyecto_que_no_es_de_python(self):
        self._revisar(escenario("tareas"))

    def test_seleccion_en_columna_con_alt_y_arrastrar(self):
        self._revisar(escenario("columna"))

    def test_las_pestanas_vuelven_al_reabrir_la_carpeta(self):
        self._revisar(escenario("sesion"))

    def test_cerrar_sin_cambios_de_verdad_no_pregunta(self):
        self._revisar(escenario("cerrar"))

    def test_buscar_paneles_sueltos_mini_y_enfoque(self):
        self._revisar(escenario("buscar"))

    def test_paleta_archivos_ordenes_simbolos_lineas_y_proyecto(self):
        self._revisar(escenario("paleta"))

    def test_pie_codificacion_saltos_sangria_y_ordenes_de_texto(self):
        self._revisar(escenario("pie"))

    def test_ficha_al_pasar_el_raton_y_ctrl_clic(self):
        self._revisar(escenario("ficha"))

    def test_arbol_al_dia_con_lo_de_fuera_y_supr_a_la_papelera(self):
        self._revisar(escenario("arbol"))

    def test_db_editar_guardar_y_consultar_con_teclado(self):
        self._revisar(escenario("basedatos"))

    def test_db_perfil_salud_y_diagrama(self):
        self._revisar(escenario("estudiar"))

    def test_db_grafica_que_filtra_sin_tirar_lo_editado(self):
        self._revisar(escenario("graficar"))

    def test_db_donde_se_usa_y_sql_que_llega_de_code(self):
        self._revisar(escenario("dbcode"))

    def test_code_manda_un_sql_a_db(self):
        self._revisar(escenario("sqlcode"))

    def test_db_panorama_densidad_y_xampp_apagado(self):
        self._revisar(escenario("panorama"))

    @unittest.skipIf(RAPIDAS, "arranca un R de verdad")
    def test_chimera_r_consola_script_tabla_grafica_y_ayuda(self):
        self._revisar(escenario("r"))

    def test_db_servidor_de_chimera_sin_xampp(self):
        self._revisar(escenario("servidor"))

    @unittest.skipIf(RAPIDAS, "CHIMERA_PRUEBAS_RAPIDAS")
    def test_launcher_abre_code_y_analisis_y_se_hablan(self):
        self._revisar(escenario("ipc"))

    @unittest.skipIf(RAPIDAS or sys.platform != "win32", "necesita Windows con GPU")
    def test_portada_con_alfa_renderizada_por_gpu(self):
        self._revisar(escenario("gpu", plataforma=None))

    @unittest.skipIf(RAPIDAS or not shutil.which("pwsh.exe"), "necesita PowerShell 7")
    def test_terminal_real_completa_cd_y_sigue_la_carpeta(self):
        self._revisar(escenario("terminal"))

    def test_cada_ventana_sale_con_cero(self):
        """Abrir y salir de verdad (`chimera.py <rol>`): los escenarios salen con
        `os._exit`, y un cierre que revienta sólo se ve aquí."""
        from chimera.apps import APPS
        for comando, rol in ((app.comando, app.rol) for app in APPS):
            with self.subTest(rol=rol):
                home = Path(tempfile.mkdtemp(prefix=f"chimera_salida_{rol}_"))
                try:
                    env = {**os.environ, "CHIMERA_HOME": str(home), "CHIMERA_SIN_RED": "1",
                           "CHIMERA_SIN_RESERVA": "1", "QT_QPA_PLATFORM": "offscreen",
                           "CHIMERA_SMOKE_MS": "2500", "PYTHONIOENCODING": "utf-8"}
                    r = subprocess.run([sys.executable, str(PAQUETE / "chimera.py"), comando], env=env,
                                       capture_output=True, text=True, encoding="utf-8", errors="replace",
                                       timeout=120)
                    registro = home / "logs" / f"{rol}.log"
                    texto = registro.read_text(encoding="utf-8", errors="replace") if registro.exists() else ""
                    self.assertEqual(r.returncode, 0, r.stderr[-1500:])
                    self.assertTrue(registro.exists(), "no llegó a abrir la ventana")
                    self.assertNotIn("excepción", texto)
                finally:
                    shutil.rmtree(home, ignore_errors=True)


if __name__ == "__main__":
    unittest.main()
