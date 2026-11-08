<p align="center"><img src="packaging/escaparate/banner.png" alt="Chimera" width="100%"></p>

<p align="center">
  <a href="https://github.com/Losif24/chimera-releases/releases/latest"><img src="https://img.shields.io/github/v/release/Losif24/chimera-releases?style=for-the-badge&label=versi%C3%B3n&color=C9A45C" alt="última versión"></a>
  <img src="https://img.shields.io/badge/Windows-10%20%7C%2011-0078D6?style=for-the-badge&logo=windows&logoColor=white" alt="Windows 10 y 11">
  <img src="https://img.shields.io/badge/Python-3.13-3776AB?style=for-the-badge&logo=python&logoColor=white" alt="Python">
  <img src="https://img.shields.io/badge/QML-Qt%206-41CD52?style=for-the-badge&logo=qt&logoColor=white" alt="QML y Qt 6">
</p>

<table>
  <tr>
    <td width="50%"><img src="packaging/escaparate/launcher.png" alt="Launcher"><p align="center"><sub><b>Launcher</b></sub></p></td>
    <td width="50%"><img src="packaging/escaparate/code.png" alt="Editor CODE"><p align="center"><sub><b>Editor CODE</b></sub></p></td>
  </tr>
  <tr>
    <td width="50%"><img src="packaging/escaparate/analisis.png" alt="Grafo de dependencias en ANÁLISIS"><p align="center"><sub><b>Grafo de dependencias en ANÁLISIS</b></sub></p></td>
    <td width="50%"><img src="packaging/escaparate/proyecto.png" alt="Explorador de proyectos"><p align="center"><sub><b>Explorador de proyectos</b></sub></p></td>
  </tr>
</table>

<p align="center"><sub>Lenguajes compatibles</sub><br><img src="https://skillicons.dev/icons?i=cpp,py,cs,js,ts,java,kotlin,go,rust,swift,dart,php,ruby,qt&perline=14" alt="C/C++, Python, C#, JavaScript, TypeScript, Java, Kotlin, Go, Rust, Swift, Dart, PHP, Ruby y QML"></p>
<p align="center"><sub>Desarrollado con</sub><br><img src="https://skillicons.dev/icons?i=py,qt,windows" alt="Python, Qt/QML y Windows"></p>

# Chimera

El mapa que un proyecto se dibuja a sí mismo.

Le señalas una carpeta y lee el código: qué hay dentro, qué hace cada archivo,
quién depende de quién y qué rituales se ha puesto el proyecto sin escribirlos
en ningún sitio. Funciona sobre **cualquier proyecto** —C/C++, Python, C#,
JavaScript/TypeScript, Java/Kotlin, Go, Rust, Swift, Dart, PHP, Ruby, QML— y guarda
un índice por proyecto: se cambia entre ellos con un desplegable.

Sin dependencias externas salvo **PySide6**, y ésa sólo para la ventana y para
exportar imágenes: todo lo de texto funciona en un Python pelado.

Trae además un editor de código de verdad —pestañas, terminal, ir a
definición, buscar referencias, renombrado seguro— que usa ese mismo índice
para navegar y para avisar en el margen si lo que acabas de escribir rompe
la arquitectura. Ver [El editor](#el-editor).

---

## Qué contesta

| Pregunta | Comando |
|---|---|
| ¿Qué es este proyecto y por dónde se empieza a leer? | `resumen` |
| ¿Qué hace este archivo y quién tira de él? | `ver <archivo>` |
| ¿Qué hay dentro y para qué sirve cada cosa? | `dentro <archivo>` |
| Si toco esto, ¿qué se rompe? | `impacto <archivo>` |
| ¿Se respeta la arquitectura? | `capas` |
| ¿Hay archivos enredados entre sí? | `ciclos` |
| ¿Cómo llega A a depender de B? | `camino <a> <b>` |
| Si añado un archivo, ¿con qué lo conecto? | `crear <capa> <.ext>` |
| Si borro esto, ¿dónde tengo que tocar? | `borrar <archivo>` |
| ¿Me lo enseñas todo de golpe? | `gui` |

Nada de lo que dice se lo inventa. Lo que hace cada archivo es su propio primer
comentario; el papel que juega sale de pruebas dentro del código; las recetas de
«cómo añadir» salen de lo que ya hacen sus iguales. Cuando algo es una conjetura
lo dice, y lo que sale vacío se queda vacío — porque un archivo sin descripción
es información: dice dónde falta documentación.

---

## Empezar

```bash
python chimera.py index C:/ruta/al/proyecto     # una vez por proyecto
python chimera.py gui                           # el launcher
python chimera.py code                          # CODE, el editor
python chimera.py analisis                      # ANÁLISIS, el grafo
python chimera.py readme                        # escribe MAPA.md dentro del proyecto
```

O arrastra la carpeta sobre `commands/indexar.bat` y abre `commands/chimera.bat`.

### Los programas

Instalado, Chimera son cinco `.exe` sobre la misma carpeta
(`%LOCALAPPDATA%\Programs\Chimera`), que salen de `apps.py`:

| Programa | Qué es |
|---|---|
| `Chimera.exe` | El launcher: las apps, la biblioteca de proyectos, novedades y ajustes. Busca actualizaciones solo. |
| `ChimeraCode.exe` | CODE: el editor con terminal. |
| `ChimeraAnalisis.exe` | ANÁLISIS: el grafo y los informes. |
| `ChimeraDB.exe` | DB: bases SQLite, PostgreSQL y MySQL. |
| `ChimeraR.exe` | R: scripts, consola, entorno, tablas, gráficas y ayuda de R. R va dentro (`{app}\r`): no hay que instalar nada. |
| `ChimeraTerminal.exe` | TERMINAL: la terminal de CODE en su propia ventana, con carpetas y comandos recientes. |

Se hablan por una tubería con nombre (`ui/ipc.py`): el doble clic en un
archivo del grafo lo abre en CODE, «Ver en ANÁLISIS» (Ctrl+Alt+A) hace lo
contrario, y cada uno arranca al otro si no está abierto. Hay una sola copia
por programa; abrir otra le pasa el encargo a la que ya corre. Los errores de
cada uno quedan en `%APPDATA%\Chimera\logs`.

### Abrir rápido

Abrir CODE en frío cuesta segundos (Qt Quick y compilar el editor). Por eso:

- **Todas las ventanas de CODE viven en un proceso y un motor de QML**
  (`AnfitrionCode` en `ui/app.py`): «un archivo solo», «Nueva ventana» y lo
  que llega por `ipc` abren otra ventana en ~0,5 s. Lo que es para «CODE» en
  general va a la última ventana usada que no sea de un archivo suelto.
- **CODE de reserva**: con el launcher abierto y CODE cerrado, el launcher
  deja uno preparado de fondo con su ventana ya creada y oculta (Ajustes →
  «Abrir CODE al instante»). El primer encargo la enseña (medido con los
  `.exe`: 0,47 s frente a 2,5-5 s) y esa reserva pasa a ser CODE. Sin
  launcher, la reserva se cierra sola.
- **Sin cargar Qt para pasar un encargo** (`entrega_rapida.py`): `ch-code
  archivo` o el clic derecho con CODE (o su reserva) abierto escriben la línea
  en la tubería y salen.
- Al abrir un archivo desde la biblioteca, el launcher se minimiza en cuanto
  se ve la ventana (Ajustes → «Minimizar el launcher al abrir un archivo»).

### Desde Win+R, la terminal y el Explorador

El instalador deja estos comandos (en Win+R y, en una terminal nueva, en
cualquier carpeta):

| Comando | Qué abre |
|---|---|
| `ch` | el launcher |
| `ch TradingTuff` · `ch C:\ruta` | la página de ese proyecto en la BIBLIOTECA |
| `ch-code` · `ch-code .` · `ch-code C:\carpeta` | CODE, con esa carpeta |
| `ch-code TradingTuff` | CODE con ese proyecto |
| `ch-code archivo.py` | una ventana de CODE sólo para ese archivo |
| `ch-an` · `ch-an .` · `ch-an TradingTuff` | ANÁLISIS con ese proyecto; una carpeta sin indexar se indexa |
| `ch-db` · `ch-db tienda.db` · `ch-db "Conexión"` | DB con esa base o esa conexión guardada |
| `ch-r` · `ch-r .` · `ch-r analisis.R` | R con esa carpeta de trabajo, o con ese script abierto |
| `ch-t` · `ch-t .` · `ch-t TradingTuff` | Chimera Terminal en esa carpeta o en la raíz de ese proyecto |

Son copias de los `.exe` con otro nombre (el nombre decide la ventana,
ver `chimera.py`), registradas en *App Paths* y con la carpeta en el `PATH`
del usuario. Y en el clic derecho del Explorador: «Abrir con Chimera CODE»
(carpetas, fondo de carpeta y archivos), «Analizar con Chimera» (carpetas),
«Abrir con Chimera DB» (bases), «Abrir con Chimera R» (scripts `.R`) y «Abrir
Chimera Terminal aquí» (carpetas y fondo de carpeta), con sus
iconos. En Windows 11 salen dentro de «Mostrar más opciones».

### Chimera Terminal por dentro

Es el `TerminalDock` de CODE en su ventana (`ui/qml/TerminalApp.qml` +
`ui/terminal_bridge.py`): pestañas, shells, dividir, buscar, completar rutas y
comandos, historial y puertos, igual que allí. Cada pestaña comparte historial con
CODE si cae dentro de un proyecto conocido. Además recuerda las carpetas por las que
pasa la shell y deja fijar favoritas (`ui/terminal_lugares.py`, en
`terminal_lugares.json`), y junta los comandos de todas las carpetas en un panel
lateral; por debajo de 820 px el panel pasa a cajón. «Abrir en» manda la carpeta a
CODE, ANÁLISIS o R.

### Chimera R por dentro

La consola es el `Rterm` del R que va dentro, en la terminal de la casa (ConPTY):
Ctrl+C, `readline()` y los mensajes en español funcionan como en R. Cada sesión
carga `r/sesion.R` (como `R_PROFILE_USER`), que al acabar cada orden deja
`estado.json` en la carpeta de la sesión (objetos, gráficas, `View()`, `?ayuda`) y
contesta lo demás —páginas de una tabla, una gráfica a otro tamaño, paquetes,
completar— desde el servidor de ayuda del propio R, en `/custom/chimera/…`. Las
gráficas se dibujan en un dispositivo sin archivo y se piden como PNG al tamaño
del panel. F5 sobre un `.R` en CODE lo ejecuta en Chimera R.

El R se prepara una vez por versión con `python packaging/r_runtime.py` (lo hace
`publicar`): baja el instalador oficial de CRAN (huella fijada), lo instala en
silencio en `build\r_runtime`, se queda con la copia y lo desinstala —en el equipo
no queda rastro de R—, lo recorta y le añade los paquetes de serie (jsonlite, DBI,
RSQLite, RPostgres, RMariaDB: binarios de CRAN con sus librerías dentro). Los
paquetes que instala el usuario van a `%APPDATA%\Chimera\r\paquetes\<versión>`.

### La biblioteca por dentro

Un clic en un proyecto de la BIBLIOTECA abre su página: los archivos con
migas de pan y filtro; doble clic entra en una carpeta o abre el archivo
**solo** en su propia ventana de CODE. Clic derecho (o los botones al pasar):
abrir, renombrar (F2), copiar (Ctrl+C, se pega también en el Explorador),
copiar la ruta, mostrar en el Explorador y mandar a la Papelera (Supr). Nuevo
archivo, nueva carpeta y Pegar (Ctrl+V, también lo copiado en el Explorador).
El menú «Proyecto» renombra el proyecto, copia la carpeta entera, guarda una
copia en otra carpeta, la reubica si se movió, lo quita de la biblioteca
(sólo el índice: los archivos no se tocan) o lo **elimina**: la carpeta
entera a la Papelera, escribiendo su nombre para confirmar. Nada sale de la
carpeta del proyecto (`ui/archivos_proyecto.py`), y la Papelera va por
`SHFileOperationW` con aviso: si algo no cabe en ella, Windows pregunta en
vez de borrarlo para siempre en silencio.

**Renombrar es de verdad.** Renombrar un archivo o una carpeta lo cambia en
disco. Renombrar el proyecto (menú «Proyecto» o clic derecho en la biblioteca)
ofrece, marcado de entrada, **cambiar también el nombre de su carpeta**: lo
que ves en el Explorador, en Propiedades y en la terminal. El registro, la raíz
guardada en el índice, los recientes de CODE y las apps abiertas siguen a la
carpeta nueva (CODE mantiene sus pestañas; ANÁLISIS reabre el proyecto). Si
Windows no deja porque algo la usa (una terminal dentro, un archivo abierto en
otro programa), no se toca nada y se explica; con un `.venv` dentro avisa de
que `pip.exe` y `activate` guardan la ruta vieja. Si la carpeta se renombró en
el Explorador, la biblioteca la encuentra sola (la hermana que tiene sus
archivos; con dos copias iguales no adivina y ofrece «Reubicar…»).

**Copiar rutas.** Un clic en la ruta de un proyecto (biblioteca o su página) la
copia como la escribe Windows; en los archivos, el botón de eslabones, Ctrl+Mayús+C
(sin nada elegido, la carpeta en la que estás), «Copiar la ruta relativa» y
Alt+Mayús+C. El árbol de CODE tiene lo mismo en su clic derecho, más «Mostrar
en el Explorador».

### Publicar una versión

Las versiones se reparten como instalador en
[Losif24/chimera-releases](https://github.com/Losif24/chimera-releases)
(público; el código sigue privado). El launcher consulta esa página, baja el
instalador en segundo plano, comprueba su huella SHA-256 y lo instala en
silencio cuando se le pide.

```bat
commands\publicar.bat                    :: todo automático: detecta cambios, elige versión y publica
commands\publicar.bat --simular          :: sólo enseña qué haría
commands\publicar.bat -m "Mensaje"       :: con tu mensaje de commit (si no, se escribe solo)
commands\publicar.bat -c "Un cambio" -c "Otro"   :: los cambios de la versión, sin preguntar
commands\escaparate.bat --capturas       :: rehace banner y capturas y los sube a chimera-releases
commands\escaparate.bat --notas          :: rehace también las notas de todas las releases
commands\build_installer.bat             :: sólo construir y probar, sin subir nada
commands\subir.bat "Mensaje del commit"  :: sólo el código, sin sacar versión
```

`publicar` compara con la última versión publicada: sin cambios no hace nada;
si sólo cambió lo que no va en el instalador (README, pruebas, guiones) sube el
código sin versión nueva; si cambió el programa saca un parche (1.0.1), o una
menor (1.1.0) si hay archivos .py/.qml nuevos o un commit que empieza por
«Añade»/«Nuevo». `--mayor`, `--menor`, `--parche` o una versión concreta lo fuerzan.
Antes de empezar comprueba Inno Setup, la rama, la sesión de `gh`, que no haya
commits en GitHub sin bajar y que ningún `.exe` de `dist` esté abierto; si algo
falla antes del commit, la versión de `__init__.py` vuelve a la de antes.

**Los cambios, a mano.** En una terminal, `publicar` pide los cambios de la versión:
un cambio por línea y una línea vacía para acabar (Enter directo usa los
automáticos). Se puede pegar mucho texto de golpe: las líneas vacías del texto
pegado no cortan, y las viñetas (`-`, `•`, `1.`) y las negritas de Markdown se
quitan. Las frases que el copiado deja pegadas se separan solas: «ya no
salen.Bloques plegados» o un título unido a su párrafo («Desfases
corregidosLínea activa: …»), sin partir nombres como `QtQuick.Controls` ni
versiones. Antes de seguir enseña la lista final. Van al commit, a las notas de
la release y a `packaging/escaparate/cambios.json`, de donde `escaparate --notas`
las rehace.

**El escaparate, solo.** Si cambió algo que sale en las capturas (QML, `render/`,
iconos), `publicar` las rehace antes del commit; con cada versión nueva, o si
cambian las imágenes, el README público o las notas, lo sube a chimera-releases
(con `--notas` si tocaste `publicar.py`, `escaparate.py` o `cambios.json`). Si
falla, la versión ya publicada no se toca y basta `python commands/escaparate.py`.
`--sin-escaparate` lo salta.

**Dos instaladores.** Cada versión sube `ChimeraSetup-X.Y.Z.exe` (con R, para
instalar desde cero) y `ChimeraUpdate-X.Y.Z_R-<runtime>.exe` (sin R y sin tocar
`{app}\r`). El launcher baja la ligera si el R instalado es ese runtime y la
completa si no (`pick_asset` en `ui/updater.py`): R se actualiza solo cuando
cambia, y el resto de actualizaciones pesan lo de siempre.

**El escaparate.** Las notas de cada release llevan el banner, las insignias,
«Cambios», «Visualización», la instalación y la huella; el README público,
además, los iconos de los lenguajes que entiende. Las imágenes salen del
programa de verdad con proyectos de demostración
(`packaging/escaparate/capturas.py`: el launcher por GPU en una ventana oculta,
CODE y ANÁLISIS sin pantalla) y viven en `escaparate/` de chimera-releases. Son
seis, de dos en dos y con el mismo tamaño por fila (`publicar.CAPTURAS`): CODE con
cambios de git reales en una tienda de ejemplo, el depurador parado en un error de
un ejercicio, reemplazar en el proyecto, el grafo de ANÁLISIS y el launcher. El
launcher sólo enseña de esas notas la lista «Cambios» (`resumen_notas` en
`ui/updater.py`): su texto Markdown no entiende el HTML y pintaría las capturas
a tamaño completo.

Los avisos `QFontDatabase: Cannot find font directory` y `This plugin does not
support raise()` eran de las ventanas de prueba sin pantalla (`offscreen`), no
del programa: las pruebas apuntan `QT_QPA_FONTDIR` a las fuentes de Windows y
los `.exe` de prueba arrancan sin consola, así que ya no salen.

Hace falta Inno Setup 6 y `gh` con sesión iniciada (`gh auth login`).

### Identidad y arte

Chimera toma su nombre y su imagen del mito de Belerofonte y la Quimera. Todo
el arte sale de grabados de **dominio público**, en `packaging/identidad/`:

| Obra | Dónde se usa | Licencia |
|---|---|---|
| *Belerofonte mata a la Quimera*, Theodoor van Thulden según Peter Paul Rubens (Pompa Introitus Ferdinandi, 1639-1641), Rijksmuseum RP-P-OB-70.279 | La portada animada del launcher | CC0 |
| *Belerofonte en Pegaso mata a la Quimera*, grabado en madera (1878), Wikimedia Commons | Los sellos e iconos (Chimera, CODE, ANÁLISIS, DB y R) | Dominio público |

Chimera R lleva dentro R 4.6.1 sin modificar (GPL-2 | GPL-3, © The R Foundation
for Statistical Computing): su `COPYING` y un `AVISO.txt` con el enlace a su código
fuente (`https://cran.r-project.org/src/base/R-4/R-4.6.1.tar.gz`) van con él en
`{app}\r`. Chimera habla con R como otro proceso, así que su licencia no cambia.

`python packaging/identidad/emblemas.py` rehace los sellos y los `.ico`;
`python packaging/identidad/portada.py` rehace el bucle de la portada.

Cualquier comando acepta `-p <proyecto>` para trabajar sobre otro sin cambiar el
activo. Los nombres de comando se pueden abreviar (`estruc` vale por
`estructura`) y los archivos se buscan por un trozo del nombre: `chartwidget`
basta, no hace falta la ruta entera.

---

## La ventana

Tres columnas: la lista a la izquierda, el grafo en medio, el texto a la
derecha. **Todo lo de la derecha se copia con un botón** — un informe que sólo
existe como píxeles acaba reescrito a mano, y ahí es donde se cuelan los errores.

Cuatro vistas del grafo, y ninguna es «todo a la vez»:

- **Rama completa** — el proyecto entero como un mapa: el arranque en el
  centro, una carpeta por bloque alrededor y sus archivos dentro. Lo que se
  queda en la propia carpeta apenas se ve; lo que cruza a otra sale encendido
  y curvando hacia el centro. Pasa el ratón por encima de un archivo y se
  encienden sólo sus conexiones: azul lo que necesita, verde quien lo necesita.
- **Capas** — una columna por carpeta, ordenadas de cimiento a cúspide. Lo rojo
  son las dependencias que van contra la arquitectura, y es lo único que hay que
  mirar aquí.
- **Vecindario** — un archivo en el centro, lo que se rompe si lo tocas a la
  izquierda y lo que necesita para funcionar a la derecha, en columnas por
  distancia. Es la vista del «¿qué toco si cambio esto?».
- **Mapa de peso** — dónde está el volumen del proyecto, en bloques anidados.
  Contesta «¿por dónde se me ha ido esto de las manos?» sin abrir un archivo.

Y tres gráficas, que contestan lo que las tablas de los informes contestan en
números: se dibujan con las mismas piezas y se copian y exportan igual.

- **Mapa de calor** — cada archivo es un punto: cuánto cambia contra cuánto
  mide. Arriba a la derecha están los grandes que además se tocan seguido, que
  es donde se rompen las cosas. Azul, los que están en un grupo enredado;
  ámbar, los que tienen una dependencia contra las capas. Sin historial de git
  el eje horizontal pasa a medir de cuánta gente depende cada archivo, y lo
  dice en el propio eje.
- **Reparto** — en qué se ha gastado el proyecto, por zona y por papel, con la
  proporción dibujada en vez de escrita.
- **Tamaños** — cuántos archivos hay de cada tamaño y de qué zona son. La
  última columna son los que ya no se leen de una vez (más de 1500 líneas):
  enseña si son la excepción o el final de una cuesta.

### Atajos

| | |
|---|---|
| `/` o `Ctrl+F` | buscar archivo |
| `1` … `7` | cambiar de vista |
| `F` | encajar el grafo en la ventana |
| `+` `-` | acercar y alejar |
| `Esc` | deseleccionar |
| `Alt+←` `Alt+→` | atrás y adelante en el historial |
| `Ctrl+P` | fijar las conexiones del archivo elegido |
| `Ctrl+C` | copiar el informe |
| `Ctrl+Shift+C` | copiar el grafo como imagen |
| `Ctrl+Shift+F` | copiar la cadena de dependencias |
| `Ctrl+S` | guardar el grafo como PNG |
| `Ctrl+R` | reindexar |

---

## El editor

CODE abre el proyecto que estás mirando en ANÁLISIS —para tocar algo que
acabas de entender, botón CODE de la barra— o cualquier carpeta suelta, sin
pasar por ningún proyecto. Pestañas, breadcrumbs, minimapa de verdad,
resaltado por lenguaje, autocompletado local (palabras, símbolos del
proyecto, palabras clave, estructuras — sin IA, a propósito) y una terminal
de verdad, todo en una ventana propia.

**Navegación con el mismo índice que ya usa el resto del programa** — nunca
adivina por texto suelto:

- **Ir a definición** (`F12`) — salta al símbolo, cruzando de archivo si
  hace falta. Si el nombre es ambiguo —dos clases sin relación con un
  método igual—, enseña las dos candidatas y deja elegir en vez de saltar a
  la primera.
- **Buscar referencias** (`Mayús+F12`) — cada mención real, línea a línea,
  dentro del mismo conjunto de archivos que ya considera seguro `donde`.
- **Posibles usos de un método** (`Ctrl+F12`) — una heurística declarada
  como tal, más allá de lo que la búsqueda segura se atreve a cruzar de
  archivo. Nunca alimenta un renombrado.
- **Renombrar símbolo** (`F2`) — vista previa completa antes de escribir
  nada; se niega si el nombre es ambiguo y no se pidió desde una definición
  concreta, o si algún archivo afectado tiene cambios sin guardar.

**El margen del editor avisa solo**: un triángulo si una línea rompe el
orden de capas, un rombo si es parte de un ciclo —con el porqué en la
burbuja, sin abrir Capas/Ciclos aparte—.

**Git sin salir del editor.** Junto a los números, una raya verde marca las
líneas nuevas desde el último commit, una ámbar las cambiadas y un triángulo
rojo dónde se borraron. Se compara lo que hay escrito, aunque no esté
guardado. Un clic en la raya enseña lo que había y **Revertir** devuelve ese
trozo a como estaba (Ctrl+Z lo deshace). En el árbol, los archivos cambiados
salen en ámbar con una `M`, los nuevos en verde con una `U`, y las carpetas
que los contienen llevan un punto; la barra de estado dice la rama y cuántos
archivos tienen cambios. `git status` corre en segundo plano y la versión del
commit se lee una vez por commit, así que escribir no espera a git.

**Plegar bloques.** Al pasar el ratón por el margen salen flechas en cada
línea que abre un bloque (por sangría, como VS Code: vale para Python, C++,
JS…). Con el ratón sobre una flecha se ilumina el bloque que se va a plegar.
Plegado, la cabecera queda tintada con una etiqueta `⋯ 12 líneas` que lo
despliega al pulsarla, y los números saltan (`20, 21, 33`). El texto sigue
entero: se guarda, se busca y se deshace igual. Las flechas pasan por encima
de lo plegado sin abrirlo, Intro al final de la cabecera crea la línea
después del bloque, y borrar a través del borde lo despliega antes; si el
cursor entra (una búsqueda, ir a definición) el bloque se abre solo.

**Varios cursores.** `Alt+clic` pone otro cursor (sobre uno que ya está, lo
quita); `Ctrl+Alt+↑/↓` añade uno en la línea de arriba o de abajo, y
`Ctrl+Mayús+L` uno en cada aparición de lo seleccionado. Escribir, borrar,
Intro, Tab, las flechas, Inicio/Fin y pegar van a todos a la vez, y cada
pulsación se deshace de una vez. Si el portapapeles trae tantas líneas como
cursores, cada uno recibe la suya. `Esc` o un clic normal los quitan.

**Reemplazar en todo el proyecto** (`Ctrl+Mayús+H`). Busca en los archivos de
la carpeta (también en una carpeta suelta, sin índice) y enseña cada
coincidencia con lo que se va tachado y lo que entra en verde; se desmarca la
que no se quiera tocar. «Reemplazar» escribe en disco conservando la
codificación y los saltos de línea de cada archivo, se salta binarios,
dependencias (`node_modules`, `dist`, `build`…) y las pestañas con cambios
sin guardar, recarga las que estaban limpias y deja **Deshacer** a mano
mientras nadie haya vuelto a tocar esos archivos.

**Búsqueda y problemas de todo el proyecto**: `Ctrl+Mayús+F` busca texto de
verdad dentro de los archivos, no sólo en sus rutas (con índice en un
proyecto, en disco en una carpeta suelta); los resultados salen agrupados por
archivo, plegables, con lo buscado resaltado. El icono de aviso enseña cada
violación de capas y cada ciclo del proyecto entero, no sólo del archivo
abierto.

**Dónde estás, siempre a la vista.** La ruta de arriba sigue hasta la clase y
la función que contienen al cursor (`servicios › carrito.py › Carrito ›
agregar`, con un clic a cada una), aunque haya cambios sin guardar. El esquema
de la derecha marca el mismo símbolo, con un icono por tipo (clase, método,
función…) y los métodos sangrados bajo su clase.

**Los colores de un IDE.** CODE no usa el negro y ámbar de ANÁLISIS, sino los
grises neutros de VS Code (Dark Modern): azul para lo activo, selección azul
oscuro, resaltado Dark+ y los 16 colores de su terminal. Las barras son finas y
el interlineado prieto, para que el sitio sea del código; el esquema empieza
cerrado y se abre con su botón.

**La ventana se adapta al ancho.** El árbol y el esquema crecen con la pantalla
(con suelo y techo); en una ventana estrecha el esquema se aparta solo, el
minimapa se estrecha o desaparece y el pie se queda con lo esencial. Sin nada
abierto, la bienvenida ofrece abrir carpeta, archivo o terminal con su atajo
dibujado al lado, lo reciente y los atajos que más tiempo ahorran.

**El árbol de archivos gestiona de verdad**: crear archivo o carpeta (clic
derecho sobre una carpeta, o los botones junto al buscador para la raíz),
mover un archivo a otra capa —reescribe con confianza los imports relativos
que puede, y lista el resto para revisar a mano en vez de adivinar—, abrir
otra carpeta o cambiar de proyecto sin volver a ANÁLISIS. Abrir o cerrar una
carpeta, o que el árbol se recargue, lo deja donde estaba (antes volvía arriba).

**Imágenes.** PNG, JPG, GIF, BMP, WebP, SVG e ICO salen en el árbol con su icono
(también las de más de 2 MB) y se abren en un visor: ajustadas al panel, zoom
con Ctrl+rueda o los botones, doble clic entre ajustar y 100 %, damero detrás
de la transparencia, y medidas, peso y formato abajo. No se editan: guardar no
hace nada y el puente se niega a escribirlas como texto.

**Scripts de shell.** Los `.sh` y `.bash` salen en el árbol (también en un
proyecto) con su icono y se abren como «Shell»: palabras de control y órdenes
internas, comentarios (sin confundir `$#` o `${#lista[@]}` con uno), cadenas,
`$VARIABLES` también dentro de comillas dobles (en simples no, como en bash),
Ctrl+/ comenta con `#` y el esquema lista sus funciones (`nombre() {` y
`function nombre`). No entran en el grafo: el índice los cuenta como archivos de
construcción.

**Autoguardado** opcional (icono de la barra): guarda 1,2 s después de
dejar de teclear, la pestaña que sea aunque hayas cambiado a otra mientras
esperaba.

**Cursor y sangría**: el cursor es una barra blanca simple. Las guías de
sangría son hilos de un píxel casi invisibles que se desvanecen en los
extremos; sólo se enciende el del bloque donde está el cursor, con el color
de su nivel, un nudo arriba y un codo donde termina (en la cabecera de un
bloque, `def …:`, se enciende su cuerpo).

**Escribir código, más cómodo**: Intro mantiene la sangría de la línea de
arriba y la aumenta sola tras abrir un bloque (`{`, `(`, `[`, o `:` en
Python); `(`, `[`, `{`, `"`, `'` y `` ` `` se cierran solos —con selección
activa, la envuelven en vez de sustituirla—, y Retroceso borra el par
entero si está vacío. Tab indenta el bloque seleccionado entero, no sólo
donde está el cursor; Mayús+Tab lo desindenta. Ctrl+/ comenta o descomenta
la línea o el bloque, con el símbolo que le toca a cada lenguaje. Ctrl+F
busca (y opcionalmente reemplaza) dentro del archivo abierto, distinto del
buscador de todo el proyecto.

**Ejecutar y depurar Python** (menú *Ejecutar*, o el ▶ junto a las pestañas).
Pensado para ejercicios: `F5` guarda y ejecuta el archivo en su propia pestaña de
la terminal, así que `input()` funciona como en cualquier consola. Si todo va
bien, lo dice (`✓ terminó sin errores · 0,42 s`). Si hay un error, el programa
**se para en la línea que falla**: queda marcada en rojo con una burbuja que
explica en español qué pasó y qué suele arreglarlo («Estás dividiendo entre
cero…», «Usas «totl», pero no existe. ¿Quisiste decir «total»?», «Estás uniendo
texto con un número…», falta de «:», sangría, índices, claves…) y el valor de
cada variable en ese momento; la terminal repite la explicación.

- **Puntos de parada**: clic a la izquierda de un número de línea (o `F9`). Se
  mueven con su línea al escribir encima.
- **Paso a paso**: `F10` empieza parado en la primera línea; en pausa, `F10` pasa a
  la siguiente, `F11` entra en la función de esa línea, `Mayús+F11` sale de ella y
  `F5` continúa. Una barra flotante sobre el código tiene los mismos botones,
  más reiniciar y detener.
- **Panel DEPURACIÓN** (en la columna del esquema): las variables, con las que
  acaban de cambiar en ámbar; las llamadas hasta ahí (clic para ir); los puntos
  de parada, y cómo terminó.
- `Ctrl+F5` ejecuta sin pausas: el error se explica y se marca igual.

**Si tienes Python instalado, funciona.** CODE busca todos los que haya —el
`.venv` del proyecto, el entorno activo, el PATH, el lanzador `py`, el registro de
Windows (donde queda apuntada cada instalación aunque no esté en el PATH), las
carpetas de siempre y Anaconda— y prueba que arranquen antes de usarlos (así se
descarta el `python.exe` de la Microsoft Store, que sin Python de la tienda sólo
abre la tienda). La búsqueda va en segundo plano: la ventana no se congela.

**Archivos con librerías.** CODE lee los `import` del archivo: si usa librerías
que no son de Python ni del proyecto, elige el Python que ya las tiene. Si no las
tiene ninguno, un aviso ofrece **Instalar y ejecutar** (`python -m pip install`
con ese mismo Python, con el nombre de pip correcto: `cv2` → `opencv-python`,
`PIL` → `pillow`…) o **Ejecutar igual**. Los `import` del propio proyecto valen
desde cualquier subcarpeta (la raíz entra en el camino de importación), y el
archivo corre como `__main__` de verdad: `pickle` y `multiprocessing` funcionan.
Sin puntos de parada no se pone la traza del depurador, así que las librerías
pesadas cargan a su velocidad; un error se para y se explica igual.

El ejecutor (`resources/depurador/chimera_depurar.py`) corre con ese Python, sólo
con la biblioteca estándar (3.8 o más), y habla con CODE por un socket local.

**La terminal integrada** abre PowerShell por defecto —completa rutas,
parámetros y cmdlets de verdad, no como `cmd.exe`—, con `cd` directo a
cualquier archivo o carpeta del árbol («Abrir terminal aquí» en el menú del
botón derecho) y comandos rápidos de un clic: los de fábrica (`git status`,
`git diff`, `git log`) más los que tú te añadas —«Gestionar comandos…», en
el mismo menú—, guardados entre sesiones.

**Autocompletado de la terminal.** Mientras escribes sale una lista encima del
cursor; **↑↓** eligen dentro de ella e **Intro** completa lo elegido, **Tab**
completa la marcada y Esc la cierra. Si no se ha tocado ninguna flecha, Intro
ejecuta lo escrito como siempre (la lista se abre sola al teclear), y con la
lista cerrada ↑↓ vuelven a ser el historial de la shell.

- **La carpeta real.** Cada shell avisa de dónde está al cambiar de carpeta
  (PowerShell con `LocationChangedAction`, sin tocar el prompt de oh-my-posh;
  `cmd` y Git Bash por su prompt), así que todo se completa desde ahí y no
  desde donde se abrió la terminal.
- **`cd`.** Subcarpetas (sin `.git`, `node_modules`…), `..` y `..\..`, la raíz
  del proyecto, la carpeta del archivo abierto y las recientes. Búsqueda
  aproximada (`cd srv` → `servicios\`) y, con dos letras o más, cualquier
  carpeta del proyecto. Al aceptar una carpeta la lista sigue abierta para
  entrar en la siguiente.
- **Argumentos.** Ramas en `git checkout`/`switch`/`merge` (la actual al final)
  y archivos cambiados en `git add`/`restore`; subcomandos de `git` y `npm`;
  scripts en `npm run`; paquetes y módulos del proyecto en `python -m`; archivos
  del tipo que toca en `python`, `node`, `pip install -r`…; proyectos de la
  biblioteca en `ch-code` y `ch-an`.
- Tras Tab de la shell o las flechas se relee la línea de la pantalla (también
  si ocupa varias filas), sin contar la predicción gris de PSReadLine.

Todo sale de `ui/terminal_complete.py` (sin Qt) y se prueba con carpetas
temporales y, en `pruebas/_ventanas.py terminal`, con una PowerShell de verdad.

### Atajos del editor

| | |
|---|---|
| `Ctrl+S` | guardar |
| `F12` | ir a definición |
| `Mayús+F12` | buscar referencias |
| `Ctrl+F12` | posibles usos de un método |
| `F2` | renombrar símbolo |
| `Ctrl+F` | buscar/reemplazar en el archivo |
| `Ctrl+Mayús+F` | buscar texto en el proyecto |
| `Ctrl+Mayús+H` | reemplazar en el proyecto |
| `Ctrl+/` | comentar/descomentar línea o bloque |
| `Ctrl+D` | duplicar línea |
| `Alt+↑` / `Alt+↓` | mover línea arriba/abajo |
| `Ctrl+Mayús+[` / `Ctrl+Mayús+]` | plegar / desplegar el bloque |
| `Ctrl+K Ctrl+0` / `Ctrl+K Ctrl+J` | plegar todo / desplegar todo |
| `Alt+clic` | otro cursor |
| `Ctrl+Alt+↑` / `Ctrl+Alt+↓` | cursor en la línea de arriba / de abajo |
| `Ctrl+Mayús+L` | un cursor en cada aparición de la selección |
| `Tab` / `Mayús+Tab` | indentar/desindentar (bloque, si hay selección) |
| `Inicio` | al primer carácter no en blanco; otra vez, a la columna 0 |
| `Ctrl+W` | cerrar pestaña |
| `Ctrl+K`, `W` | cerrar todas las pestañas (clic derecho en una pestaña: las demás, las de la derecha, las guardadas, copiar su ruta) |
| `Ctrl+Tab` / `Ctrl+Mayús+Tab` | siguiente / anterior pestaña |
| `Ctrl+B` | mostrar/ocultar el árbol de archivos |
| `Ctrl+Mayús+Ñ` | mostrar/ocultar la terminal |
| ``Ctrl+Mayús+` `` | nueva terminal |
| `Ctrl++` / `Ctrl+-` / `Ctrl+0` | zoom del editor |
| `F5` | ejecutar (para en errores y puntos) · continuar |
| `Ctrl+F5` | ejecutar sin pausas (en un proyecto que no es Python: reiniciar lo que corre en la terminal, como Next.js o Nest) |
| `F10` / `F11` / `Mayús+F11` | paso a paso: siguiente línea / entrar / salir |
| `F9` | poner o quitar punto de parada |
| `Mayús+F5` / `Ctrl+Mayús+F5` | detener / reiniciar (en un proyecto que no es Python, lo que corre en la terminal) |
| `Ctrl+Z` / `Ctrl+Y` | deshacer / rehacer |

Todos se cambian en *Preferencias → Atajos de teclado…*: «Cambiar» y se pulsa
la combinación. Se guardan en `%APPDATA%\Chimera\atajos.json` (sólo lo que
difiere de fábrica, en `ui/atajos.py`); si la combinación ya era de otra
acción, se le quita a esa y se avisa.

---

## Todos los comandos

```
index  <ruta> [nombre]     lee un proyecto entero y lo registra
proyectos                  los que ya conoce
olvidar <nombre>           quita un proyecto del registro

resumen                    qué es este proyecto y por dónde se empieza
ver     <archivo>          ficha: qué define, de quién depende y quién de él
dentro  <archivo>          qué hay dentro y para qué sirve cada cosa
impacto <archivo>          qué se entera si lo tocas, por anillos
flujo   <archivo>          la cadena de dependencias, aguas arriba y abajo
estructura [carpeta]       el árbol: carpeta, archivo y qué hay dentro
donde   <Simbolo>          dónde se define un nombre y quién lo usa
buscar  <texto>            los archivos cuya ruta contiene ese texto

capas                      el orden de las capas, los ciclos y las violaciones
ciclos                     grupos de archivos enredados entre sí
camino  <origen> <destino> cómo llega un archivo a depender de otro
conv                       las convenciones que el proyecto se ha puesto solo

crear   <capa> <.ext> [qobject]   con qué hay que conectar un archivo nuevo
borrar  <archivo>                 dónde hay que tocar para quitarlo, en orden

pruebas [nombre]           comprueba el programa entero, sin abrir la ventana

readme  [destino.md]       el mapa completo del proyecto en Markdown
rama    [salida.png] [--vista rama|capas|peso]
                           todo el proyecto en una imagen, sin abrir la ventana
gui     [nombre]           abre la ventana
```

---

## Cómo está montado

```
chimera.py          la puerta; sólo despacha
chimera/
  core/              leer el código, indexarlo y analizarlo.  SIN Qt.
    model.py           el vocabulario: datos puros, sin comportamiento
    langs/             una ficha por lenguaje; añadir uno es añadir una fila
    scan/              leer un archivo y quedarse con los hechos
    store/             guardar el índice (SQLite) y volver a preguntárselo
                       y no volver a leer lo que no ha cambiado
    analysis/          grafo, capas, convenciones, jerarquía, medidas,
                       referencias/renombrado, diagnósticos y mover archivos
    resolve.py         a qué archivo apunta un import, en cualquier lenguaje
    build.py           el único sitio donde se ve el proyecto entero
  db/                Chimera DB: motores, esquema, cambios.  SIN Qt.
  r/                 Chimera R: dónde está su R, qué se manda a la consola,
                     la ayuda, y sesion.R (lo que corre dentro de R).  SIN Qt.
  report/            un informe se construye UNA vez; texto y Markdown lo leen
  render/            colores, colocación y dibujo
  ui/                la ventana, en Qt Quick — más el editor de código, la
                     terminal y el resaltado de sintaxis
  cli/               la línea de órdenes
pruebas/             comprobarlo todo sin abrir una ventana
```

La regla que sostiene el reparto: **`core`, `report` y las tres cuartas partes
de `render` no importan Qt**. Se puede indexar un proyecto, analizarlo, sacar
cualquier informe y calcular dónde cae cada nodo del grafo sin abrir una
ventana — que es lo que permite comprobarlo con una aserción en lugar de con una
captura de pantalla.

### Cómo se comprueba

```bash
python chimera.py pruebas          # todo
python chimera.py pruebas resolve  # sólo un archivo de pruebas
```

Sin nada instalado: `unittest` viene con Python, y una herramienta que presume
de no necesitar dependencias no puede necesitar una para comprobarse.  Cada
prueba escribe un proyecto de mentira en una carpeta temporal y lo indexa de
verdad, porque lo que se rompe casi nunca es una función: es el acuerdo entre
dos — el escáner guardaba `.model` y el que resolvía buscaba `model.py`, y cada
uno por separado hacía exactamente lo que decía su documentación.

`test_ventanas.py` abre las ventanas de verdad, cada escenario en su propio
proceso y con datos temporales: las tres cargan sin avisos de QML; el launcher
arranca CODE y ANÁLISIS como procesos reales y se pasan encargos; y la portada
se renderiza con la GPU (ventana oculta) para comprobar que la lámina se ve.
También recorre la página de un proyecto (crear, renombrar, F2, `ch <ruta>`),
`ch-code archivo` y Ctrl+Mayús+Ñ en CODE; el escenario `editor` pliega,
escribe con varios cursores, lee las marcas de un repositorio git temporal y
reemplaza en disco; el escenario `ejecutar` pulsa F5 sobre un ejercicio con
`input()`, escribe en la terminal y recorre punto de parada, entrar en la función
y el error. `test_biblioteca.py`, `test_atajos.py`, `test_edicion.py`,
`test_git_y_reemplazar.py` y `test_depurar.py` (el ejecutor contra un CODE de
mentira) prueban lo de debajo sin ventanas.
`CHIMERA_PRUEBAS_RAPIDAS=1` salta los dos lentos.
Los escenarios `puertos` (el panel PUERTOS contra una CLI de mentira) y `reiniciar`
(un solo Ctrl+C corta, Ctrl+F5 reinicia, sobre una consola real) cubren lo último
de la terminal; `test_enlaces.py`, `test_tuneles.py` y `test_interrumpir.py` van sin ventanas.
Bajo mucha carga algún escenario de consola real falla por tiempos y pasa solo:
se relanza con `-k <nombre>` antes de dar nada por roto.

### Decisiones que no hay que deshacer

- **En C++ una definición no se distingue de una llamada por la sangría.** Un
  proyecto que mete todo dentro de `namespace x {` escribe `void Clase::metodo()`
  con la misma sangría que `std::sort(...)`. Lo que las separa es lo que viene
  detrás: la definición lleva cuerpo, la llamada acaba en `;`. Y la lista de
  argumentos no cruza saltos de línea, o una llamada multilínea con lambda dentro
  alcanza la `{` de la lambda y se cuela.
- **En Python la sangría SÍ es la estructura.** Se lee para colgar cada método de
  su clase; sin eso `__init__` sale como una función suelta del módulo.
- **Una caché que no se puede invalidar no se pone.**  El indexado reutiliza
  los hechos de los archivos que no han cambiado, y eso es correcto exactamente
  mientras «cómo se leen los archivos» siga siendo lo mismo.  Por eso la huella
  del escáner se guarda con el índice y se comprueba al abrirlo: una caché que
  se queda vieja no hace el programa lento, lo hace mentiroso.
- **El vecindario va en columnas y no en anillos.**  Un radio fijo por salto
  reparte los vecinos por una circunferencia, y una circunferencia de 270 px de
  radio tiene 1 700 de perímetro: con tarjetas de 172 px, veinte vecinos ya se
  montan unos sobre otros.  En un proyecto real eran 116 vecinos y 587 parejas
  de tarjetas encimadas.  En columnas no se solapan nunca, porque cada tarjeta
  se coloca a partir de las que ya están puestas y no de un ángulo.
- **Un import trae el nombre del MÓDULO, no el del archivo.**  Sólo C y C++
  escriben `#include "UI/Theme.hpp"`; los demás escriben `from .model import
  Edge`, `use crate::model` o `import './utils'`.  Casar eso contra `model.py`
  no es comparar el final de una ruta: hay que pasar los puntos y los `::` a
  barras, contar lo relativo desde quien importa y saber que una carpeta
  importada es su `__init__.py`.  Mientras eso no estuvo, un proyecto Python
  entero salía indexado con CERO dependencias internas — capas al 100 % de
  salud, ningún ciclo, ningún impacto. Un mapa en blanco no se distingue de un
  mapa perfecto si nadie comprueba la diferencia, y por eso ahora hay pruebas.
- **Con una sola palabra en común no se resuelve nada.**  `import numpy.testing`
  no puede acabar apuntando al `testing.py` de casa por compartir la última
  palabra: para casar una ruta de varias partes hay que acertar al menos dos.
  Resolver de más no es ser generoso, es inventar dependencias — y una
  dependencia inventada es peor que una perdida, porque la perdida se nota al
  usar el mapa y la inventada se cree.
- **Las menciones por nombre son cosa de los archivos de registro.**  Un
  `.vcxproj` que escribe `chartwidget.cpp` acopla de verdad.  Aplicar lo mismo
  al código convierte cualquier variable que se llame como un archivo en una
  flecha: un `self.commands` apuntando a `commands.py`.  Eran trescientas
  dependencias inventadas en un proyecto de cincuenta archivos.
- **Comentarios y cadenas se blanquean, no se borran.** El texto limpio y el
  original quedan siendo el mismo mapa, así que se busca la definición en uno y
  se lee el comentario que tiene encima en el otro.
- **Un nombre que definen dos archivos no sirve de pista.** `Overview`, `Index` o
  `Layers` existen tres veces en un proyecto mediano sin ninguna relación entre
  ellos; atribuirlos al primero inventa dependencias y luego ciclos.
- **Las capas se ordenan por proporción, no por número de flechas.** Contando en
  bruto, una capa de dos archivos siempre parece la más básica, y el arranque del
  programa acaba en el suelo de la pila con todo lo que hace contado como
  violación.
- **Ir a definición y buscar referencias no cruzan de archivo para un método
  si eso significa adivinar.** La arista `EdgeKind.SYMBOL` sólo existe para
  nombres con un único dueño en todo el proyecto; para un método —`Clase.
  metodo`— cruzar de archivo exigiría saber de qué tipo es cada
  `objeto.metodo()`, y este programa no tiene inferencia de tipos, a
  propósito. «Posibles usos» (`Ctrl+F12`) SÍ cruza, con una pista textual en
  vez de una prueba del grafo, y por eso nunca alimenta un renombrado: una
  conjetura declarada no es lo mismo que un hecho verificado.
- **Mover un archivo a otra capa sólo reescribe los imports que puede
  reescribir con confianza matemática** —relativos, con puntos o con
  barras—; los absolutos, los `use`/`crate::` con raíz con nombre, las
  menciones por nombre en un `.vcxproj` se dejan listados para revisar a
  mano. Adivinar mal aquí no produce un informe equivocado: produce código
  que deja de compilar.

---

## La terminal de CODE por dentro

**Qué hace**

- **Enlaces.** `http(s)://` con IP o `localhost` (terminal y editor) se abre con
  `Ctrl+clic` en el navegador del sistema (`app.abrirUrl`). Detección en `ui/enlaces.py`
  y `TerminalCore.js` (`linkAt`); en el editor, `EditorPane.qml` (`_urlBajo`) y `ui/edicion.py` (`urlEn`).
- **Puertos.** Pestaña PUERTOS del dock: comparte un puerto con un enlace de
  internet (Dev Tunnels). Visibilidad: sólo yo / repositorio de GitHub / cualquiera.
  Inicia sesión con GitHub por código e instala la CLI si falta. `VigilaPuertos` (en
  `ui/terminal.py`) avisa de los puertos que ve imprimir a la terminal.
- **Un solo Ctrl+C.** Con un `.cmd` en marcha, `cmd.exe` pregunta «¿Desea terminar el
  trabajo por lotes (S/N)?» por cada capa (envoltorio de F5, `npm.cmd`, `next.cmd`…).
  `ui/interrumpir.py` (`RespondeLotes`) contesta la letra e Intro, y **sólo** si a la vez:
  lo último tecleado fue Ctrl+C, la pregunta es lo último que escribió la consola, la
  ventana de 20 s sigue abierta y todo lo vivo bajo la shell es `cmd.exe`. Nunca toca la
  pregunta de un programa (`del *.*`).
- **Reiniciar.** `Ctrl+F5` / `Ctrl+Mayús+F5` / botón del dock (ciclo); `Mayús+F5` detiene.
  Pestaña de programa (`tarea:ejecutar`): guarda, regenera el envoltorio y relanza en la
  misma pestaña. Pestaña de shell: `TerminalPanel.restartCommand()` lee los registros
  OSC 133, manda Ctrl+C, espera al prompt (2.º Ctrl+C a los 4 s, se rinde a los 15 s) y
  repite el mismo comando. Git Bash no emite OSC 133: no es reiniciable.
- **Rendimiento.** Menos coste en `linkAt` y en la búsqueda de la CLI (`_en_el_path`); `stop()` espera a que muera el
  árbol anterior antes de relanzar (si no, el puerto sigue ocupado: EADDRINUSE).

**Piezas**

| Pieza | Archivo |
|---|---|
| Sesión pty (ConPTY), lector, `VigilaPuertos` | `ui/terminal.py` |
| Respuesta a «¿terminar el trabajo por lotes?» | `ui/interrumpir.py` |
| URLs, `sin_ansi` | `ui/enlaces.py` |
| Dev Tunnels: estado y acciones (`Tuneles`, creado dentro del dock) | `ui/tuneles.py` |
| Argumentos y lectura de la CLI `devtunnel` (puro, sin Qt) | `ui/tuneles_cli.py` |
| Envoltorio de F5 por lenguaje | `ui/tareas.py` |
| Dock (pestañas, botones, estado) | `ui/qml/components/TerminalDock.qml` |
| Una terminal (render, OSC 133, `restartCommand`) | `ui/qml/components/TerminalPanel.qml` |
| Panel PUERTOS | `ui/qml/components/PuertosPanel.qml` |
| Menús · atajos · paleta | `MenusCode.qml` · `ui/atajos.py` (`FABRICA`) · `ui/paleta_code.py` |
| Despacho de órdenes (`orden()`) | `ui/qml/components/CodeEditor.qml` |

## Cómo añadir cosas a CODE

Una acción nueva se cablea en cuatro sitios que deben decir lo mismo: **atajo**
(`FABRICA`), **orden** (`orden()` en `CodeEditor.qml`), **menú** (`MenusCode.qml`) y
**paleta** (`paleta_code.py`). Si falta uno, la acción existe pero no se encuentra.

1. **Acción con atajo, menú y paleta** (p. ej. «Reiniciar»).
   - `ui/atajos.py`: `"grupo.accion": ("Grupo", "Etiqueta", ["Ctrl+…"])`. Si se repite
     un atajo, quien lo tenía lo pierde y se avisa; busca antes.
   - `CodeEditor.qml`: un `Shortcut { sequences: root.atajo("grupo.accion"); onActivated: root.orden("grupo.accion") }`
     y un `case "grupo.accion":` en `orden()`.
   - `MenusCode.qml`: `MenuAction { text: …; hint: root.textoAtajo("grupo.accion"); onTriggered: root.orden("grupo.accion") }`.
   - `paleta_code.py`: una fila `("grupo.accion", "Grupo", "Texto en español llano")`.
   - Prueba: `test_atajos.py` (sin choques) y, si toca la ventana, un escenario.
2. **Panel o componente QML nuevo.**
   - Crea `ui/qml/components/Nombre.qml` (se empaqueta solo: el `.spec` copia `ui/qml`).
     Colores sólo de `theme.*` (grises + blanco; sin color), movimiento breve y
     `theme.reducedMotion` respetado; textos en español llano.
   - Cárgalo con `Loader`/`Perezoso` desde quien lo usa (así no cuesta al arrancar), como
     `puertosCarga.setSource("PuertosPanel.qml", {…})` en `TerminalDock.qml`.
   - Si es una vista del dock: añade su valor a `vista` y su pestaña junto a `puertosTab`.
   - Lo que necesite de Python entra por propiedad (`property var tuneles`), no por global.
3. **Lógica nueva en Python.**
   - Lo que no necesita Qt va en un módulo puro (como `tuneles_cli.py`, `enlaces.py`,
     `interrumpir.py`) con su `test_*.py` sin ventana.
   - Lo que QML llama: `QObject` con `@Slot` / `Property` / `Signal`, registrado con
     `QmlElement` (importado en `ui/app.py`, como `from . import tuneles`) y creado en el
     QML que lo usa, o expuesto en el puente (`ui/bridge.py`, `ui/r_bridge.py`).
   - Procesos externos: hilo aparte y `_Trabajo` (job de Windows) para que mueran con la ventana.
4. **Función nueva de la terminal.**
   - Eventos de la pty: `TerminalSession._read_loop` (hilo lector; nada de Qt allí, usa señales).
   - Teclas hacia la pty: `TerminalSession.write()`.
   - Qué hay corriendo: `emu.commands`, `atPrompt`, `altActive` en `TerminalPanel.qml`.
   - Estado para botones: súbelo del panel al dock en `_sincronizar()` (`puedeDetener`, `puedeReiniciar`).
5. **Lenguaje o tipo de proyecto con F5 propio.** `ui/tareas.py` decide el comando y el
   envoltorio; la clave de pestaña es `tarea:ejecutar`. Para que sea reiniciable no hace
   falta más: `rerunRequested(key)` → `_volverAEjecutar` → `_lanzarTarea`.
6. **Pantalla o ventana nueva.** Mira «Los programas» y `ui/app.py` (`APPS` en `apps.py`).
7. **Prueba nueva.**
   - Sin ventana: `pruebas/test_algo.py` (`unittest`; carpetas temporales, nunca datos reales).
   - Con ventana: función en `pruebas/_ventanas.py`, alta en `ESCENARIOS`, y su
     `test_…` en `test_ventanas.py` con `escenario("nombre", timeout=…)`. Los escenarios
     fallan también por avisos de QML. Se corren con
     `pytest pruebas/test_ventanas.py -k nombre`; `_ventanas.py` nunca a mano (escribiría en tus datos).
   - Una consola real tarda ~3 s en estar lista: espera ≥1 s tras ver el prompt antes de mandar Ctrl+C.

Detalles que muerden: `ui/terminal.py`, `MenusCode.qml`, `_ventanas.py`, `test_ventanas.py` y
`ui/app.py` van con saltos de línea CRLF; el resto, LF. Se conserva el de cada archivo.

### Prompt para pedir cambios en CODE

```
Trabaja en Chimera CODE (C:\Users\Pc\Desktop\chimera, PySide6 + QML, sólo Windows).
Lee primero el README (secciones «La terminal de CODE por dentro» y «Cómo añadir cosas a CODE»).

Estructura: ui/*.py = lógica y puentes Qt; ui/qml/components/*.qml = interfaz;
CodeEditor.qml despacha las órdenes (orden()); atajos en ui/atajos.py (FABRICA); menús en
MenusCode.qml; paleta en ui/paleta_code.py; terminal = ui/terminal.py (pty) +
TerminalPanel.qml (una terminal) + TerminalDock.qml (pestañas, PUERTOS, botones).
Lo que no necesita Qt va en módulos puros con prueba sin ventana.

Reglas: grises + blanco, sin color; textos visibles en español llano; comentarios de 2-4
líneas; conserva CRLF/LF de cada archivo; no abras la app, ni los bancos, ni mi escritorio;
_ventanas.py sólo vía `pytest pruebas/test_ventanas.py -k <nombre>`; no hagas commit salvo
que lo pida; al acabar lista los archivos tocados.

Pedido: <qué quiero>.
Antes de editar, localiza los 4 sitios del cableado (atajo, orden, menú, paleta) y el
componente QML afectado. Añade pruebas (sin ventana y, si toca la ventana, un escenario),
córrelas y dime qué quedó sin verificar en vivo.
```

---

## Rendimiento

Medido sobre un proyecto C++ de 248 archivos y 128 000 líneas:

| | al principio | primera versión | ahora |
|---|---:|---:|---:|
| indexar de cero | 20,1 s | 3,3 s | **3,4 s** |
| **volver a indexar** | 20,1 s | 3,3 s | **0,3 s** |
| recorrer el árbol | 1,00 s | 0,01 s | **0,01 s** |
| leer y analizar | 25,5 s | 3,1 s | **0,07 s** (sin cambios) |
| volver a un proyecto ya abierto | — | 60 ms | **0,8 ms** |

De dónde sale lo primero: quitar comentarios y cadenas con una expresión
compilada en vez de un bucle carácter a carácter; partir el archivo en líneas
una vez en lugar de una vez por símbolo; ejecutar cada regla de clasificación
sólo cuando la palabra que necesita está en el archivo; podar las carpetas de
dependencias en la puerta en vez de listarlas y descartarlas; y repartir la
lectura entre núcleos cuando hay archivos suficientes para que compense.

De dónde sale lo segundo, que es lo que se nota de verdad: **no se vuelve a leer
lo que no ha cambiado**. Entre dos indexados seguidos —tocar dos archivos y
pulsar `Ctrl+R`— lo que ha cambiado son dos archivos, y volver a analizar los
otros doscientos cuarenta y seis era pagar tres segundos por dos. Los hechos de
cada archivo se guardan junto a su fecha y su tamaño; el que coincida en las dos
cosas no se abre siquiera.

La caché se tira entera y sola en cuanto cambia el escáner: se guarda la huella
de los archivos que deciden cómo se lee el código, y si no coincide no se
reutiliza nada. Sin eso, tocar una expresión regular dejaría el proyecto
indexado con los veredictos viejos y sin nada en la pantalla que lo delate — el
peor fallo posible en una herramienta cuyo trabajo es decir la verdad sobre un
proyecto. La caché ocupa un 15 % más de índice y ahorra el 95 % del tiempo.

Y preguntarle al índice ya construido es instantáneo: el resumen completo de un
proyecto de 248 archivos se calcula en 70 ms. La ventana además deja abiertos
los tres últimos proyectos con todo lo que llevaran calculado, así que volver a
uno del desplegable no cuesta nada.
