# chimera

> Mapa generado por Chimera. Todo lo de aquí sale del código, no de la memoria de nadie. 71 archivos · 14.577 líneas · 11 carpetas · Python.

## Qué es esto

- **Lenguajes** — Python
- **Arranca en** — __main__.py
- **Tamaño medio** — 205 líneas por archivo
- **Documentado** — 68 de 71 archivos (96 %) dicen algo de sí mismos
- **Salud de capas** — 95 % de las dependencias entre carpetas van en el sentido correcto

## Por dónde se empieza

*Lo que el arranque pone en marcha directamente. Es el orden de lectura de un proyecto que no conoces.*

| arranca | papel | capa | qué es |
|---|---|---|---|
| main.py | entrada | cli | El `-p <proyecto>` se quita ANTES de mirar cuál es el comando |

## Cómo se reparte

*Clasificado por lo que hace cada archivo POR DENTRO —qué importa, de qué hereda, qué métodos define— y no por la carpeta donde está. En un proyecto con meses encima esas dos cosas dejan de coincidir.*

| zona | archivos | líneas | qué es |
|---|---:|---:|---|
| gráfica | 25 | 4.986 | Lo que se ve y lo que responde al ratón. Cambiar algo aquí no cambia ningún resultado: cambia cómo se lee. |
| lógica | 24 | 6.879 | Donde se calcula y se decide. Un cambio aquí cambia los números que salen en pantalla, aunque la pantalla no se toque. |
| infraestructura | 13 | 2.423 | De dónde vienen los datos y dónde se quedan: red, APIs, base de datos, ficheros. |
| otros | 9 | 289 | Sin señales suficientes para clasificarlo. Suele ser pegamento. |

- lógica — 23 archivos
- entrada — 15 archivos
- almacén — 13 archivos
- gráfico — 10 archivos
- otro — 9 archivos
- tipos — 1 archivo

## Lo que conviene mirar

> **Ojo:** 3 dependencias van contra la arquitectura: una capa de abajo tirando de una de arriba.

> 6 archivos que nadie importa, nadie usa y nadie nombra. No son borrables sin mirar —a un arranque no lo llama nadie— pero merecen un vistazo.

> 1 archivos pasan de las mil quinientas líneas. Ya no se leen de una sentada.

## El orden deducido

*Nadie escribe qué capa va debajo de cuál: se deduce de quién llama a quién. La de arriba del todo es la que depende de todo y de la que no depende nadie — el arranque.*

| nivel | capa | archivos | líneas | papel dominante |
|---:|---|---:|---:|---|
| 0 | core | 30 | 5.542 | lógica |
| 1 | render | 6 | 2.030 | lógica |
| 2 | report | 5 | 1.275 | lógica |
| 3 | (raíz) | 3 | 101 | entrada |
| 4 | cli | 5 | 738 | lógica |
| 5 | ui | 8 | 2.771 | gráfico |
| 6 | pruebas | 14 | 2.120 | entrada |

## Quién llama a quién

| de | a | flechas | sentido |
|---|---|---:|---|
| pruebas | core | 18 | correcto |
| ui | render | 10 | correcto |
| ui | core | 9 | correcto |
| cli | core | 4 | correcto |
| pruebas | render | 4 | correcto |
| render | core | 3 | correcto |
| report | core | 3 | correcto |
| (raíz) | cli | 2 | HACIA ATRÁS |
| cli | render | 2 | correcto |
| cli | (raíz) | 1 | correcto |
| cli | report | 1 | correcto |
| cli | ui | 1 | HACIA ATRÁS |
| ui | report | 1 | correcto |

## Dependencias hacia atrás  (3)

*Una capa de abajo tirando de una de arriba. Es lo único que hay que mirar en esta vista.*

| salta | desde | hasta | archivo | hacia |
|---:|---|---|---|---|
| +1 | (raíz) | cli | __main__.py | main.py |
| +1 | cli | ui | commands.py | __init__.py |
| +1 | (raíz) | cli | chimera.py | main.py |

## Archivos enredados entre sí  (0 grupos)

*Un grupo donde desde cualquier archivo se llega a cualquier otro. No se puede compilar por separado, ni entender por separado, ni sacar uno sin arrastrar a los demás.*

> **Bien:** Ninguno.

## Las piezas maestras

*Los archivos de los que más gente depende. No son los más importantes: son los más CAROS de tocar, porque un cambio ahí se propaga a todo lo que hay debajo.*

| archivo | dependen de él | depende de | líneas | papel | qué es |
|---|---:|---:|---:|---|---|
| core/model.py | 26 | 0 | 182 | tipos | Qué clase de archivo es, no qué lenguaje habla |
| pruebas/util.py | 12 | 5 | 92 | almacén | Deja en el disco un árbol de archivos descrito como un diccionario |
| core/store/repository.py | 10 | 2 | 278 | almacén | La caché |
| render/theme.py | 9 | 1 | 202 | lógica | Los colores del cromo: lo que no depende del proyecto que se mire |
| core/langs/__init__.py | 7 | 2 | 23 | lógica | Los lenguajes que este programa entiende, y cómo se pregunta por ellos |
| core/analysis/__init__.py | 6 | 12 | 282 | lógica | Un proyecto indexado, con todo lo deducible a mano y calculado una vez |
| render/layout.py | 5 | 4 | 619 | lógica | Cómo se elige el color de un nodo |
| core/analysis/graph.py | 5 | 1 | 299 | lógica | El alcance de un cambio |
| core/store/registry.py | 5 | 2 | 212 | almacén | Empaquetado: `__file__` cuelga del directorio temporal donde PyInstaller descomp |
| core/build.py | 4 | 6 | 458 | lógica | El historial de git también se pregunta aquí, aunque no sea una deducción |
| render/painter.py | 4 | 2 | 454 | gráfico | El repintado |
| render/scene.py | 4 | 0 | 303 | lógica | La localización |

## (raíz)/*.py   (3 archivos)

*(sin patrón claro)*

## cli/*.py   (5 archivos)

*(sin patrón claro)*

## core/*.py   (30 archivos)

*(sin patrón claro)*

## pruebas/*.py   (14 archivos)

*(sin patrón claro)*

## render/*.py   (6 archivos)

*(sin patrón claro)*

## report/*.py   (5 archivos)

*(sin patrón claro)*

## ui/*.py   (8 archivos)

*(sin patrón claro)*

## Restos y avisos

### Nadie los nombra  (6)

Ni los importa nadie, ni usan sus símbolos, ni aparecen en el sistema de compilación. Suelen ser restos.

- cli/__init__.py
- core/__init__.py
- core/store/__init__.py
- pruebas/__init__.py
- render/__init__.py
- report/__init__.py

### Archivos que ya pesan demasiado

| archivo | líneas | papel |
|---|---:|---|
| ui/bridge.py | 1.573 | lógica |

### Sin una palabra de sí mismos  (3)

Lo que sale vacío se queda vacío, y eso es información: dice dónde falta documentación.

- report/__init__.py — 28 líneas
- pruebas/__init__.py — 24 líneas
- render/__init__.py — 21 líneas

## El árbol

```
└─ (raíz)/   71 archivos · 14.577 líneas · lógica
   ├─ cli/   5 archivos · 738 líneas · lógica
   │  ├─ cli/__init__.py   otro · 6 líneas
   │  ├─ command.py   lógica · 159 líneas
   │  ├─ commands.py   gráfico · 402 líneas
   │  ├─ console.py   lógica · 86 líneas
   │  └─ main.py   entrada · 85 líneas
   ├─ core/   30 archivos · 5.542 líneas · almacén
   │  ├─ core/analysis/   11 archivos · 2.391 líneas · almacén
   │  │  ├─ analysis/__init__.py   lógica · 282 líneas
   │  │  ├─ architecture.py   lógica · 180 líneas
   │  │  ├─ churn.py   almacén · 125 líneas
   │  │  ├─ conventions.py   lógica · 271 líneas
   │  │  ├─ diagnostics.py   almacén · 141 líneas
   │  │  ├─ graph.py   lógica · 299 líneas
   │  │  ├─ hierarchy.py   almacén · 183 líneas
   │  │  ├─ metrics.py   lógica · 185 líneas
   │  │  ├─ mover.py   almacén · 295 líneas
   │  │  ├─ references.py   almacén · 359 líneas
   │  │  └─ search.py   almacén · 71 líneas
   │  ├─ core/langs/   3 archivos · 378 líneas · lógica
   │  │  ├─ langs/__init__.py   lógica · 23 líneas
   │  │  ├─ definitions.py   otro · 202 líneas
   │  │  └─ spec.py   lógica · 153 líneas
   │  ├─ core/scan/   6 archivos · 926 líneas · lógica
   │  │  ├─ scan/__init__.py   otro · 13 líneas
   │  │  ├─ pipeline.py   lógica · 95 líneas
   │  │  ├─ roles.py   gráfico · 321 líneas
   │  │  ├─ scanner.py   almacén · 246 líneas
   │  │  ├─ source.py   lógica · 173 líneas
   │  │  └─ walker.py   lógica · 78 líneas
   │  ├─ core/store/   6 archivos · 922 líneas · almacén
   │  │  ├─ store/__init__.py   otro · 11 líneas
   │  │  ├─ cache.py   almacén · 142 líneas
   │  │  ├─ registry.py   almacén · 212 líneas
   │  │  ├─ repository.py   almacén · 278 líneas
   │  │  ├─ schema.py   almacén · 169 líneas
   │  │  └─ writer.py   almacén · 110 líneas
   │  ├─ core/__init__.py   otro · 2 líneas
   │  ├─ build.py   lógica · 458 líneas
   │  ├─ model.py   tipos · 182 líneas
   │  └─ resolve.py   lógica · 283 líneas
   ├─ pruebas/   14 archivos · 2.120 líneas · entrada
   │  ├─ pruebas/__init__.py   otro · 24 líneas
   │  ├─ test_busqueda.py   entrada · 63 líneas
   │  ├─ test_diagnosticos.py   entrada · 139 líneas
   │  ├─ test_dibujo.py   entrada · 236 líneas
   │  ├─ test_estable.py   entrada · 208 líneas
   │  ├─ test_incremental.py   entrada · 168 líneas
   │  ├─ test_indexado.py   entrada · 242 líneas
   │  ├─ test_mover.py   entrada · 181 líneas
   │  ├─ test_nucleo.py   entrada · 128 líneas
   │  ├─ test_referencias.py   entrada · 264 líneas
   │  ├─ test_registro.py   entrada · 73 líneas
   │  ├─ test_resolve.py   entrada · 221 líneas
   │  ├─ test_riesgo.py   entrada · 81 líneas
   │  └─ util.py   almacén · 92 líneas
   ├─ render/   6 archivos · 2.030 líneas · lógica
   │  ├─ render/__init__.py   otro · 21 líneas
   │  ├─ icons.py   gráfico · 431 líneas
   │  ├─ layout.py   lógica · 619 líneas
   │  ├─ painter.py   gráfico · 454 líneas
   │  ├─ scene.py   lógica · 303 líneas
   │  └─ theme.py   lógica · 202 líneas
   ├─ report/   5 archivos · 1.275 líneas · lógica
   │  ├─ report/__init__.py   lógica · 28 líneas
   │  ├─ blocks.py   lógica · 165 líneas
   │  ├─ markdown.py   lógica · 120 líneas
   │  ├─ reports.py   lógica · 776 líneas
   │  └─ text.py   lógica · 186 líneas
   ├─ ui/   8 archivos · 2.771 líneas · gráfico
   │  ├─ ui/__init__.py   otro · 6 líneas
   │  ├─ app.py   gráfico · 99 líneas
   │  ├─ bridge.py   lógica · 1.573 líneas
   │  ├─ graphitem.py   gráfico · 310 líneas
   │  ├─ highlighter.py   gráfico · 434 líneas
   │  ├─ iconprovider.py   gráfico · 47 líneas
   │  ├─ models.py   gráfico · 169 líneas
   │  └─ terminal.py   gráfico · 133 líneas
   ├─ __init__.py   otro · 4 líneas
   ├─ __main__.py   entrada · 10 líneas
   └─ chimera.py   entrada · 87 líneas
```

## (raíz)/   (71 archivos · 14.577 líneas)

El mapa que un proyecto se dibuja a sí mismo. Le señalas una carpeta y lee el código: qué hay dentro, qué hace cada archivo, quién depende de quién y qué rituales se ha puesto el proyecto sin escribirlos

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| __init__.py | otro | 4 | chimera — el mapa que un proyecto se dibuja a sí mismo.""" |
| __main__.py | entrada | 10 | Permite `python -m chimera`, además del `python chimera.py` de siempre.""" |
| chimera.py | entrada | 87 | !/usr/bin/env python3 |

## cli/   (5 archivos · 738 líneas)

5 archivos (2 de lógica, 1 de otro, 1 de gráfico). Zona lógica. La usan: (raíz). Depende de: core/store, render, (raíz).

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| cli/__init__.py | otro | 6 | La linea de ordenes.  Anadir un comando es una clase, no tocar una tabla.""" |
| command.py | lógica | 159 | Lo que un comando recibe ya masticado.""" |
| commands.py | gráfico | 402 | proyectos |
| console.py | lógica | 86 | El color es opcional y se detecta, no se supone.**  Si la salida va a un |
| main.py | entrada | 85 | El `-p <proyecto>` se quita ANTES de mirar cuál es el comando.  Escribirlo delante —`chimera -p ChessLab resumen`— es lo natural, y antes contestaba  |

### command.py — 13 declaraciones, 7 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 26 | clase | Context | Lo que un comando recibe ya masticado. |
| 35 | método | Context.view | El proyecto abierto.  Se abre la primera vez que se pide. |
| 49 | método | Context.close |  |
| 54 | método | Context.arg |  |
| 59 | método | Context.file | El archivo que pide el usuario, buscado con tolerancia. |
| 77 | clase | Command | Un comando de la línea de órdenes. |
| 86 | método | Command.run |  |
| 91 | clase | Registry | El catálogo de comandos.  Abierto a extensión, cerrado a modificación. |
| 96 | método | Registry.register |  |
| 101 | método | Registry.get |  |
| 108 | método | Registry.suggest | El comando más parecido a lo que se ha escrito mal. |
| 119 | método | Registry.__iter__ |  |
| 127 | función | resolve_project | Separa `-p <proyecto>` del resto de los argumentos. |

### commands.py — 24 declaraciones, 1 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 21 | función | _render |  |
| 27 | clase | Index |  |
| 33 | método | Index.run |  |
| 63 | clase | Projects |  |
| 91 | clase | Forget |  |
| 107 | clase | Overview |  |
| 117 | clase | Show |  |
| 127 | clase | Inside |  |
| 137 | clase | Impact |  |
| 147 | clase | Flow |  |
| 157 | clase | Structure |  |
| 168 | clase | Where |  |
| 178 | clase | Search |  |
| 202 | clase | Layers |  |
| 212 | clase | Cycles |  |
| 222 | clase | PathBetween |  |
| 245 | clase | Conventions |  |
| 255 | clase | Risk |  |
| 266 | clase | New |  |
| 280 | clase | Delete |  |
| 291 | clase | Readme |  |
| 308 | clase | Branch |  |
| 348 | clase | Gui |  |
| 361 | clase | Pruebas | Comprobar el programa sin abrir una ventana. |

### console.py — 9 declaraciones, 4 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 28 | función | _supported |  |
| 45 | función | paint |  |
| 51 | función | out | El resultado del comando.  Esto es lo que se puede redirigir. |
| 56 | función | note | Progreso y contexto.  Va por el canal de errores a propósito. |
| 61 | función | ok |  |
| 65 | función | warn |  |
| 69 | función | fail | Dice qué ha fallado y se va.  Sin traza: el usuario no ha roto nada. |
| 75 | función | heading |  |
| 79 | función | width | El ancho de la terminal, acotado: una ventana de 300 columnas hace tablas |

### main.py — 2 declaraciones, 0 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 20 | función | usage |  |
| 51 | función | main |  |

## core/   (30 archivos · 5.542 líneas)

30 archivos (12 de lógica, 12 de almacén, 4 de otro). Zona infraestructura. La usan: pruebas, ui, cli.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| core/__init__.py | otro | 2 | El núcleo: leer código, indexarlo y analizarlo.  Sin Qt en ninguna parte.""" |
| build.py | lógica | 458 | El historial de git también se pregunta aquí, aunque no sea una deducción. |
| model.py | tipos | 182 | Qué clase de archivo es, no qué lenguaje habla.""" |
| resolve.py | lógica | 283 | : Un `using MyApp.Views` de C# o un `import "myapp/store"` de Go nombran una : carpeta entera, y lo correcto es enlazar con todo lo que hay dentro.  P |

### build.py — 19 declaraciones, 10 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 52 | clase | BuildReport | Lo que costó indexar, para poder decirlo en vez de mostrar una barra. |
| 68 | método | BuildReport.total_seconds |  |
| 72 | método | BuildReport.total_edges |  |
| 76 | función | build |  |
| 129 | función | _stats | Fecha y tamaño de cada archivo, en una pasada. |
| 146 | función | _split |  |
| 171 | función | _assign_layers | Reasigna capa y carpeta quitando el prefijo común.  Devuelve el prefijo. |
| 183 | función | _layer_prefix | Hasta dónde hay que bajar para encontrar las capas de verdad. |
| 219 | función | _common_prefix | Las carpetas que comparten TODOS los archivos de código. |
| 235 | función | _resolve | 2 · las aristas |
| 245 | función | _import_edges | Un include o import por arista, resuelto contra el propio proyecto. |
| 292 | función | _es_solo_la_puerta |  |
| 322 | función | _symbol_edges |  |
| 386 | función | _mention_edges | Quién nombra a quién por nombre de archivo. |
| 440 | clase | _Clock | Cronómetro por etapa.  Sirve para decir dónde se fue el tiempo. |
| 443 | método | _Clock.__init__ | Cronómetro por etapa.  Sirve para decir dónde se fue el tiempo.""" |
| 448 | método | _Clock.__call__ |  |
| 452 | método | _Clock.__enter__ |  |
| 456 | método | _Clock.__exit__ |  |

### model.py — 13 declaraciones, 11 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 17 | clase | Kind | Qué clase de archivo es, no qué lenguaje habla. |
| 24 | clase | Role | El papel que juega un archivo, deducido de su contenido. |
| 44 | método | Role.zone | El corte gordo, para cuando el papel exacto da igual. |
| 62 | clase | EdgeKind | Cómo se enteró el índice de que A depende de B. |
| 77 | clase | Symbol | Una cosa declarada en un archivo. |
| 92 | método | Symbol.short | El nombre sin el envoltorio: `Clase.metodo` → `metodo`. |
| 98 | clase | FileFacts | Lo que se sabe de un archivo tras leerlo UNA vez. |
| 126 | método | FileFacts.defines |  |
| 131 | clase | Edge | A depende de B, y por qué vía. |
| 142 | clase | FolderNode | Un nodo del árbol de carpetas.  Se recorre recursivamente. |
| 162 | método | FolderNode.walk | Recorrido en profundidad, este nodo primero. |
| 168 | método | FolderNode.find | Busca un nodo por ruta, bajando sólo por la rama que puede tenerlo. |
| 178 | método | FolderNode.dominant_role |  |

### resolve.py — 11 declaraciones, 8 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 56 | clase | ImportResolver | El índice de rutas del proyecto, y la respuesta a «¿qué archivo es esto?». |
| 65 | método | ImportResolver.__init__ |  |
| 102 | método | ImportResolver.es_puerta | Si este archivo es la puerta de una carpeta y no un destino. |
| 107 | método | ImportResolver.resolve | la pregunta |
| 145 | método | ImportResolver._from_root |  |
| 169 | método | ImportResolver._as_filename | las cinco vías |
| 199 | método | ImportResolver._relative_route | `..langs.spec` desde `core/scan/x.py` → `core/langs/spec`. |
| 212 | método | ImportResolver._at | Lo que hay exactamente en esa ruta: un archivo, o una carpeta. |
| 235 | método | ImportResolver._by_suffix | `chimera.core.model` → el archivo cuya ruta acaba así. |
| 252 | método | ImportResolver._best |  |
| 275 | función | _tail_overlap | Cuántos segmentos comparten dos rutas contando desde el final. |

## core/analysis/   (11 archivos · 2.391 líneas)

11 archivos (6 de almacén, 5 de lógica). Zona infraestructura. La usan: pruebas, cli, core. Depende de: core, core/store, core/langs.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| analysis/__init__.py | lógica | 282 | Un proyecto indexado, con todo lo deducible a mano y calculado una vez.""" |
| architecture.py | lógica | 180 | El signo.**  En el diseño anterior esta prueba estaba invertida en los tres |
| churn.py | almacén | 125 | : Se pregunta desde `core.build`, en el hilo del worker de indexado —nunca : desde el hilo de la ventana, que es donde vivía antes esta llamada y : do |
| conventions.py | lógica | 271 | Un sitio donde casi todo el grupo está apuntado.""" |
| diagnostics.py | almacén | 141 | Un aviso sobre una línea concreta de un archivo.""" |
| graph.py | lógica | 299 | El alcance de un cambio.**  Si tocas una cabecera no se rompe quien la |
| hierarchy.py | almacén | 183 | Lo que se puede decir de una carpeta sin que nadie lo haya escrito.""" |
| metrics.py | lógica | 185 | Un archivo caro de tocar, con el porqué medido.""" |
| mover.py | almacén | 295 | Una línea que sí se sabe reescribir con confianza.""" |
| references.py | almacén | 359 | Un nombre que define más de un archivo sin relación —`Overview` en dos |
| search.py | almacén | 71 | : Con menos letras, casi cualquier archivo del proyecto encaja: una : búsqueda así no filtra nada, sólo tarda. |

### analysis/__init__.py — 43 declaraciones, 15 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 47 | clase | ProjectView | Un proyecto indexado, con todo lo deducible a mano y calculado una vez. |
| 50 | método | ProjectView.__init__ | Un proyecto indexado, con todo lo deducible a mano y calculado una vez.""" |
| 56 | método | ProjectView.files |  |
| 60 | método | ProjectView.by_path |  |
| 64 | método | ProjectView.root |  |
| 68 | método | ProjectView.folder_of |  |
| 73 | método | ProjectView.graph | El grafo estructural: lo que rompe la compilación si se mueve. |
| 79 | método | ProjectView.simple_edges | Las aristas como pares, para quien sólo necesita el dibujo. |
| 93 | método | ProjectView.mentioned |  |
| 98 | método | ProjectView.architecture |  |
| 102 | método | ProjectView.layer_order |  |
| 105 | método | ProjectView.is_backward | Si esta arista concreta va contra la arquitectura. |
| 115 | método | ProjectView.learner |  |
| 119 | método | ProjectView.groups |  |
| 123 | método | ProjectView.anomalies |  |
| 128 | método | ProjectView.tree |  |
| 132 | método | ProjectView.folders |  |
| 135 | método | ProjectView.folder_insight |  |
| 141 | método | ProjectView.hotspots |  |
| 145 | método | ProjectView.orphans |  |
| 149 | método | ProjectView.giants |  |
| 153 | método | ProjectView.crossroads |  |
| 157 | método | ProjectView.churn | Cuántos commits ha tocado cada archivo.  `{}` si no hay historial. |
| 171 | método | ProjectView.risk |  |

… y 19 más.

### architecture.py — 9 declaraciones, 6 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 32 | clase | LayerLink | Cuántas veces una capa llama a otra. |
| 41 | clase | Violation | Una dependencia que va hacia abajo en la pila, o sea al revés. |
| 52 | clase | Architecture | La foto de capas de un proyecto. |
| 63 | método | Architecture.rank |  |
| 69 | método | Architecture.is_backward | Depender de una capa que está POR ENCIMA en la pila. |
| 79 | método | Architecture.health | De 0 a 1: qué parte de las flechas entre capas va en el buen sentido. |
| 89 | función | analyse | Deduce el orden de las capas y encuentra a quien se lo salta. |
| 141 | función | _order_layers |  |
| 175 | función | instability |  |

### churn.py — 3 declaraciones, 3 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 28 | función | git_churn | Cuántos commits ha tocado cada archivo.  `{}` si no hay git que |
| 60 | función | git_line_changes | Qué líneas de `path` cambiaron desde el último commit —para la franja |
| 100 | función | _parse_hunks | `--unified=0` deja cada tramo cambiado en una sola cabecera |

### conventions.py — 19 declaraciones, 10 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 39 | clase | Convention | Un sitio donde casi todo el grupo está apuntado. |
| 49 | método | Convention.strength |  |
| 53 | método | Convention.is_rule |  |
| 58 | clase | Group | Los archivos que juegan el mismo papel, y lo que casi todos hacen. |
| 67 | método | Group.size |  |
| 71 | método | Group.rules |  |
| 75 | método | Group.habits |  |
| 79 | método | Group.required_includes |  |
| 84 | clase | Anomaly | Un archivo que se salta una convención de su grupo. |
| 98 | función | group_key |  |
| 103 | clase | ConventionLearner | Aprende los rituales de un proyecto mirando lo que hace la mayoría. |
| 106 | método | ConventionLearner.__init__ | Aprende los rituales de un proyecto mirando lo que hace la mayoría.""" |
| 126 | método | ConventionLearner.loud | Archivos que nombran a media base de código. |
| 148 | método | ConventionLearner.learn | aprender |
| 164 | método | ConventionLearner._conventions |  |
| 178 | método | ConventionLearner._common_includes |  |
| 191 | método | ConventionLearner.anomalies | anomalías |
| 203 | método | ConventionLearner.advise_new | consejo para lo que aún no existe |
| 233 | método | ConventionLearner.advise_delete | plan de borrado |

### diagnostics.py — 7 declaraciones, 6 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 27 | clase | Diagnostic | Un aviso sobre una línea concreta de un archivo. |
| 36 | clase | ProjectDiagnostic | Un `Diagnostic`, pero con el archivo delante — para la lista de |
| 46 | función | _read |  |
| 53 | función | _line_containing | La primera línea que contiene `needle` tal cual —para el texto crudo |
| 64 | función | _line_of_word | La primera línea donde `word` aparece como palabra suelta —para el |
| 77 | función | file_diagnostics | Violaciones de capas y ciclos que salen de ESTE archivo, con línea. |
| 124 | función | project_diagnostics | Cada aviso de capas/ciclos de TODO el proyecto, no sólo de un |

### graph.py — 18 declaraciones, 8 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 46 | clase | Cycle | Un grupo de archivos que no se pueden entender por separado. |
| 53 | método | Cycle.size |  |
| 57 | método | Cycle.is_pair |  |
| 62 | clase | DependencyGraph | El grafo, con las respuestas caras guardadas. |
| 76 | método | DependencyGraph.of |  |
| 101 | método | DependencyGraph.depends_on | vecinos |
| 104 | método | DependencyGraph.used_by |  |
| 108 | método | DependencyGraph.fan_in |  |
| 112 | método | DependencyGraph.fan_out |  |
| 116 | método | DependencyGraph.edge_count |  |
| 120 | método | DependencyGraph.rings | alcance, por anillos |
| 146 | método | DependencyGraph.reach |  |
| 160 | método | DependencyGraph.path_between | Un camino de dependencias entre dos archivos, el más corto que haya. |
| 191 | método | DependencyGraph.cycles | Todos los grupos de archivos enredados entre sí, de cualquier tamaño. |
| 211 | método | DependencyGraph._components | Componentes fuertemente conexos (Tarjan), con pila explícita. |
| 266 | método | DependencyGraph.cyclic_nodes |  |
| 270 | método | DependencyGraph.depths | profundidad desde el arranque |
| 293 | función | _unwind |  |

### hierarchy.py — 11 declaraciones, 7 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 31 | clase | FolderInsight | Lo que se puede decir de una carpeta sin que nadie lo haya escrito. |
| 41 | método | FolderInsight.zone |  |
| 44 | método | FolderInsight.describe | Una frase que diga para qué es la carpeta. |
| 63 | función | build_tree | El árbol de carpetas del proyecto, ya plegado. |
| 82 | función | _ensure | El nodo de una ruta, creando de camino los que falten. |
| 99 | función | _fold | Suma hacia arriba: cada nodo acumula lo suyo y lo de sus hijos. |
| 120 | función | flatten | El árbol como lista, en orden de lectura y sin perder la profundidad. |
| 126 | función | insight |  |
| 161 | función | _read_readme | Si hay un README dentro, manda: lo escribió una persona. |
| 177 | función | dominant_zone |  |
| 181 | función | role_mix |  |

### metrics.py — 16 declaraciones, 7 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 30 | clase | Hotspot | Un archivo caro de tocar, con el porqué medido. |
| 40 | método | Hotspot.instability | 0 = cimiento (todos dependen de él, él de nadie); 1 = hoja. |
| 46 | método | Hotspot.is_crossroads |  |
| 50 | método | Hotspot.cost | Cuánto arrastra un cambio aquí: gente que se entera por líneas. |
| 55 | función | hotspots |  |
| 65 | función | crossroads | Los que están en medio de todo: muchos dependen de ellos y ellos de muchos. |
| 71 | clase | RiskFile | Un archivo caro de tocar Y que se toca seguido: las dos mitades de |
| 83 | método | RiskFile.risk |  |
| 87 | función | risk_hotspots |  |
| 104 | función | orphans |  |
| 119 | función | giants |  |
| 127 | función | undocumented | Los que no dicen ni una palabra de sí mismos. |
| 140 | clase | Overview | El resumen de una pantalla: lo que se dice antes de mirar nada. |
| 157 | método | Overview.doc_share |  |
| 161 | método | Overview.average_lines |  |
| 165 | función | overview |  |

### mover.py — 13 declaraciones, 7 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 34 | clase | ImportRewrite | Una línea que sí se sabe reescribir con confianza. |
| 44 | clase | MovePlan |  |
| 56 | clase | MoveResult |  |
| 65 | función | _read |  |
| 72 | función | _route | La ruta sin extensión, tal como la usa `resolve.py` para casar |
| 82 | función | _spec_of |  |
| 90 | función | _climb_and_segments | Cuántos niveles hay que subir desde `from_dir` para llegar a un |
| 102 | función | _new_dotted | `from . import x` es un punto = «mi propia carpeta»; cada nivel de |
| 110 | función | _new_pathlike |  |
| 117 | función | _rewrite | La nueva forma de `raw`, escrita desde `from_dir` hacia `to_route` — |
| 129 | función | _line_rewrite |  |
| 142 | función | move_plan | Lo que cambiaría al mover `path` a la capa `new_layer`. No escribe |
| 210 | función | apply_move | Calcula el plan y lo ejecuta: escribe el archivo en su ruta nueva |

### references.py — 15 declaraciones, 11 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 69 | clase | Reference | Una mención real de un símbolo, con su línea exacta. |
| 79 | clase | RenameFile | Lo que cambiaría en UN archivo si el renombrado sigue adelante. |
| 89 | clase | RenamePlan | El resultado de calcular un renombrado, sin haber escrito nada aún. |
| 98 | método | RenamePlan.total |  |
| 103 | clase | RenameResult | Lo que de verdad se llegó a escribir. |
| 120 | función | _relevant_paths | A cuál de los archivos que definen el nombre se refiere `current_path`. |
| 137 | función | _candidate_files | Los archivos donde puede haber una mención de verdad de `name`, |
| 150 | función | _lines_by_path |  |
| 158 | función | _read |  |
| 165 | función | definitions_of |  |
| 180 | función | find_references | Cada mención real de `name`, línea a línea, en el conjunto seguro. |
| 211 | función | rename_plan | Lo que cambiaría si se renombra `name` a `new_name`. No escribe nada. |
| 271 | función | apply_rename | Calcula el plan y escribe cada archivo afectado. |
| 305 | función | _class_prefix | El envoltorio de un nombre cualificado: `Clase.metodo` → `Clase`, |
| 316 | función | possible_method_uses | Usos PROBABLES de un método fuera del archivo que lo define — una |

### search.py — 3 declaraciones, 0 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 32 | clase | Hit |  |
| 38 | función | _read |  |
| 45 | función | search_text |  |

## core/langs/   (3 archivos · 378 líneas)

3 archivos (2 de lógica, 1 de otro). Zona lógica. La usan: core, core/scan, ui.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| langs/__init__.py | lógica | 23 | Los lenguajes que este programa entiende, y cómo se pregunta por ellos.""" |
| definitions.py | otro | 202 | En C y C++ un tipo llega sin que nadie lo pida: una cabecera arrastra a las que ella incluye.  Por eso aquí el rastro de símbolos NO se condiciona a q |
| spec.py | lógica | 153 | La ficha de un lenguaje.  Inmutable: se comparte entre procesos.""" |

### langs/__init__.py — 3 declaraciones, 1 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 8 | función | of | El lenguaje de una extensión, o None si no es código que sepamos leer. |
| 13 | función | source_extensions |  |
| 17 | función | names |  |

### spec.py — 9 declaraciones, 4 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 32 | clase | LanguageSpec | La ficha de un lenguaje.  Inmutable: se comparte entre procesos. |
| 81 | método | LanguageSpec.mask | Reconoce comentarios y cadenas de este lenguaje, en una pasada. |
| 108 | método | LanguageSpec.blank | Comentarios y cadenas a ESPACIOS, sin mover una sola posición. |
| 124 | clase | LanguageRegistry | El catálogo de lenguajes, abierto a extensión y cerrado a modificación. |
| 135 | método | LanguageRegistry.register |  |
| 141 | método | LanguageRegistry.of |  |
| 145 | método | LanguageRegistry.extensions |  |
| 148 | método | LanguageRegistry.__iter__ |  |
| 151 | método | LanguageRegistry.__len__ |  |

## core/scan/   (6 archivos · 926 líneas)

6 archivos (3 de lógica, 1 de otro, 1 de gráfico). Zona lógica. La usan: core/store, core, ui. Depende de: core, core/langs.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| scan/__init__.py | otro | 13 | Leer el código y quedarse con los hechos.  Nada de esto sabe de Qt ni de SQL.""" |
| pipeline.py | lógica | 95 | : Por debajo de esto, repartir cuesta más de lo que ahorra. |
| roles.py | gráfico | 321 | El cedazo.**  Cada regla lleva delante una lista de palabras sueltas, y la |
| scanner.py | almacén | 246 | Archivos donde un proyecto APUNTA sus archivos: no tienen símbolos, pero son la mitad del acoplamiento real de cualquier proyecto compilado. `.txt` NO |
| source.py | lógica | 173 | : Aperturas de comentario que no son el comentario de línea del lenguaje. |
| walker.py | lógica | 78 | : Carpetas que nunca contienen fuente propia: dependencias, artefactos de : compilación y metadatos de herramientas. |

### pipeline.py — 5 declaraciones, 1 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 33 | función | scan_all |  |
| 54 | función | _default_workers |  |
| 60 | función | _scan_serial |  |
| 72 | función | _scan_parallel |  |
| 85 | función | _scan_one | El trabajo de un hijo.  Toma cadenas porque cruzan el proceso más barato |

### roles.py — 8 declaraciones, 4 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 64 | clase | Rule | Una prueba: cuánto pesa, cómo se reconoce y cómo se le explica a alguien. |
| 85 | método | Rule.matches |  |
| 95 | función | _tokens | Una regla que se contesta mirando el vocabulario del archivo. |
| 100 | función | _rule |  |
| 220 | clase | Verdict | El veredicto y las pruebas que lo sostienen. |
| 228 | método | Verdict.proof_text |  |
| 232 | método | Verdict.margin | Cuánto le saca el ganador al segundo. |
| 245 | función | classify |  |

### scanner.py — 6 declaraciones, 6 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 76 | función | kind_of | Qué clase de archivo es, o None si a este programa no le dice nada. |
| 86 | función | scan | Los hechos de un archivo.  None si no es un archivo que sepamos leer. |
| 141 | función | _import_names | Lo que un archivo importa: rutas de módulo, y nada más. |
| 172 | función | _symbols | Las declaraciones del archivo, cada una con su comentario. |
| 199 | función | _nest_by_indent | En Python la sangría ES la estructura. |
| 219 | función | _bases | De qué hereda cada clase del archivo. |

### source.py — 12 declaraciones, 9 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 33 | clase | SourceText | Un archivo leído, con todo lo que cuesta calcular ya calculado. |
| 40 | método | SourceText.lines |  |
| 44 | método | SourceText.line_starts | Desplazamiento del primer carácter de cada línea. |
| 53 | método | SourceText.code | El texto con comentarios y cadenas en blanco, misma longitud. |
| 62 | método | SourceText.line_count |  |
| 65 | método | SourceText.line_of | Número de línea (desde 1) de una posición.  Búsqueda binaria. |
| 69 | método | SourceText.line_text | El texto de una línea (desde 1), o cadena vacía si no existe. |
| 75 | método | SourceText.indent_of |  |
| 80 | método | SourceText.file_doc | documentación |
| 99 | método | SourceText.doc_above | El comentario que hay JUSTO encima de una definición. |
| 127 | método | SourceText.doc_below | La documentación que va DENTRO, justo debajo de la firma. |
| 157 | método | SourceText._uncomment | El contenido de una línea de comentario. |

### walker.py — 2 declaraciones, 1 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 36 | función | walk |  |
| 56 | función | _descend | Recorrido recursivo en profundidad, saltándose ramas enteras. |

## core/store/   (6 archivos · 922 líneas)

6 archivos (5 de almacén, 1 de otro). Zona infraestructura. La usan: core/analysis, pruebas, cli. Depende de: core, core/scan.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| store/__init__.py | otro | 11 | Guardar el índice y volver a preguntárselo.  Lo único que sabe de SQLite.""" |
| cache.py | almacén | 142 | Por qué fecha Y tamaño, y no un hash del contenido.**  Un hash obliga a leer |
| registry.py | almacén | 212 | Empaquetado: `__file__` cuelga del directorio temporal donde PyInstaller descomprime el programa en cada arranque, y ese directorio desaparece al cerr |
| repository.py | almacén | 278 | La caché.**  Las tablas de un proyecto indexado no cambian mientras la ventana |
| schema.py | almacén | 169 | Una sola tabla de aristas.**  El diseño anterior tenía tres —includes, usos de |
| writer.py | almacén | 110 | Vuelca hechos y aristas a un archivo SQLite. |

### cache.py — 7 declaraciones, 5 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 60 | función | signature | La huella del escáner: cambia en cuanto cambia cómo se lee el código. |
| 74 | clase | ScanCache | Los hechos de la vez anterior, listos para reutilizar. |
| 77 | método | ScanCache.__init__ | Los hechos de la vez anterior, listos para reutilizar.""" |
| 83 | método | ScanCache.size |  |
| 87 | método | ScanCache.read | Lo guardado la última vez, si sirve para hoy. |
| 111 | método | ScanCache.take | Los hechos de este archivo si no ha cambiado desde la última vez. |
| 126 | función | write |  |

### registry.py — 18 declaraciones, 7 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 44 | clase | Project | Un proyecto conocido: dónde vive su código y dónde su índice. |
| 56 | método | Project.db_path |  |
| 61 | método | Project.root_path |  |
| 65 | método | Project.when |  |
| 71 | método | Project.indexed_ok |  |
| 75 | método | Project.root_ok |  |
| 79 | método | Project.stale | Si el código se ha tocado después del último indexado. |
| 108 | método | Project.deep_stale | Como `stale`, pero de verdad: recorre el árbol entero en vez de |
| 135 | función | slug | Nombre por defecto: el de la carpeta, limpio para un nombre de archivo. |
| 141 | función | _load |  |
| 151 | función | _save | Escribe al lado y renombra: o está el registro entero o está el viejo. |
| 160 | función | _project | Tolera registros de versiones anteriores, que no tenían todos los campos. |
| 166 | función | all_projects | Los proyectos conocidos, el último indexado primero. |
| 172 | función | get |  |
| 177 | función | last |  |
| 182 | función | register |  |
| 197 | función | forget |  |
| 210 | función | db_path_for |  |

### repository.py — 31 declaraciones, 14 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 35 | clase | ProjectSource | Lo mínimo que necesita saber el análisis sobre un proyecto. |
| 38 | método | ProjectSource.files | Lo mínimo que necesita saber el análisis sobre un proyecto.""" |
| 39 | método | ProjectSource.edges |  |
| 40 | método | ProjectSource.root | : Archivos de los que hay uno por carpeta: su nombre no identifica a nadie. |
| 51 | clase | FileRow | Una fila de `files`, con los tipos ya puestos. |
| 62 | método | FileRow.__init__ |  |
| 78 | método | FileRow.name | El nombre con el que se reconoce el archivo en una lista. |
| 92 | método | FileRow.__repr__ |  |
| 96 | clase | Repository | El índice de un proyecto, sólo de lectura y con memoria. |
| 105 | método | Repository.close |  |
| 108 | método | Repository.__enter__ |  |
| 111 | método | Repository.__exit__ |  |
| 116 | método | Repository.meta |  |
| 124 | método | Repository.schema_version |  |
| 132 | método | Repository._all_files |  |
| 137 | método | Repository._by_path |  |
| 146 | método | Repository.file |  |
| 149 | método | Repository.find | Los archivos cuya ruta contiene el texto buscado. |
| 164 | método | Repository.by_role |  |
| 168 | método | Repository.folders |  |
| 172 | método | Repository.stems | Nombre de archivo sin extensión → ruta.  Para resolver menciones. |
| 178 | método | Repository._symbols_by_path |  |
| 189 | método | Repository.symbols |  |
| 192 | método | Repository.find_symbols | Los símbolos cuyo nombre contiene el texto buscado, con su archivo. |

… y 7 más.

### schema.py — 3 declaraciones, 3 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 124 | función | connect_read | Una conexión de sólo lectura, configurada para preguntar mucho. |
| 133 | función | connect_write | Una conexión para construir el índice de cero. |
| 155 | función | create | Deja la base vacía y con la forma correcta. |

### writer.py — 6 declaraciones, 2 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 20 | clase | IndexWriter | Vuelca hechos y aristas a un archivo SQLite. |
| 33 | método | IndexWriter.__init__ |  |
| 39 | método | IndexWriter.__enter__ |  |
| 42 | método | IndexWriter.__exit__ |  |
| 45 | método | IndexWriter.write |  |
| 98 | método | IndexWriter.close | Cerrar de verdad, no confiar en el recolector. |

## pruebas/   (14 archivos · 2.120 líneas)

14 archivos (12 de entrada, 1 de otro, 1 de almacén). Zona gráfica. No la usa ninguna otra carpeta. Depende de: core, core/analysis, render.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| pruebas/__init__.py | otro | 24 | — |
| test_busqueda.py | entrada | 63 | Con una letra, cualquier archivo del proyecto encaja: no filtra, |
| test_diagnosticos.py | entrada | 139 | `core` acaba por debajo de `ui` en el orden de capas: dos archivos de `ui` importan de `core` (tráfico hacia dentro) y sólo uno de `core` importa de ` |
| test_dibujo.py | entrada | 236 | Un archivo con muchos vecinos: el caso en que la vista se rompía.""" : Treinta archivos tirando del mismo, que es lo que pasa con cualquier : módulo d |
| test_estable.py | entrada | 208 | Un proyecto con empates a propósito: capas con las mismas flechas.""" |
| test_incremental.py | entrada | 168 | Todo lo que el índice sabe, en una cadena comparable.""" |
| test_indexado.py | entrada | 242 | lo que el índice tiene que saber |
| test_mover.py | entrada | 181 | Los mismos casos que `test_resolve.py`, invertidos.""" |
| test_nucleo.py | entrada | 128 | Blanquear** es cambiar comentarios y cadenas por espacios sin mover una sola |
| test_referencias.py | entrada | 264 | by_short_name |
| test_registro.py | entrada | 73 | `deep_stale()` recorre el árbol entero; `stale()` sólo la raíz.""" |
| test_resolve.py | entrada | 221 | `from .model import Edge` es el hermano de al lado.""" |
| test_riesgo.py | entrada | 81 | Una carpeta cualquiera, sin `.git`: la respuesta es «no se sabe», |
| util.py | almacén | 92 | Deja en el disco un árbol de archivos descrito como un diccionario.""" |

### test_busqueda.py — 7 declaraciones, 1 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 12 | clase | Busqueda |  |
| 27 | método | Busqueda.test_encuentra_las_dos_apariciones_del_mismo_archivo |  |
| 33 | método | Busqueda.test_no_encuentra_lo_que_no_esta |  |
| 38 | método | Busqueda.test_busqueda_de_una_letra_no_busca_nada | Con una letra, cualquier archivo del proyecto encaja: no filtra, |
| 45 | método | Busqueda.test_case_insensitive_por_defecto |  |
| 49 | método | Busqueda.test_case_sensitive_cuando_se_pide |  |
| 54 | método | Busqueda.test_la_linea_que_devuelve_esta_recortada |  |

### test_diagnosticos.py — 16 declaraciones, 6 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 21 | clase | Diagnosticos | `core` acaba por debajo de `ui` en el orden de capas: dos archivos de `ui` importan de `core` (tráfico hacia dentro) y sólo uno de |
| 61 | método | Diagnosticos.test_violacion_de_capas_se_marca_en_la_linea_del_import |  |
| 69 | método | Diagnosticos.test_el_lado_que_no_rompe_nada_no_sale | `ui/pantalla.py` es a quien apunta la violación, no quien la |
| 75 | método | Diagnosticos.test_ciclo_se_marca_en_las_dos_puntas_sin_violacion_de_capas |  |
| 82 | método | Diagnosticos.test_sin_violaciones_ni_ciclos_sale_vacio |  |
| 85 | método | Diagnosticos.test_archivo_fuera_del_indice_sale_vacio_sin_reventar |  |
| 88 | método | Diagnosticos.test_project_diagnostics_junta_todo_el_proyecto |  |
| 95 | método | Diagnosticos.test_project_diagnostics_coincide_con_file_diagnostics | Lo que junta `project_diagnostics` no puede decir algo distinto |
| 105 | clase | CambiosDeGit |  |
| 107 | método | CambiosDeGit.test_una_carpeta_sin_git_no_revienta |  |
| 110 | método | CambiosDeGit.test_insercion_pura_marca_added | `-10,0` — nada se borró — `+11,3` — tres líneas nuevas desde la 11. |
| 115 | método | CambiosDeGit.test_modificacion_marca_modified |  |
| 119 | método | CambiosDeGit.test_borrado_puro_marca_removed_sobre_la_linea_de_encima | `+7,0` — nada queda en el archivo nuevo en ese punto. |
| 124 | método | CambiosDeGit.test_una_sola_linea_sin_coma_cuenta_como_una | Sin `,cuenta`, git da por hecho que es exactamente una línea. |
| 129 | método | CambiosDeGit.test_varios_tramos_se_acumulan |  |
| 133 | método | CambiosDeGit.test_texto_sin_cabeceras_no_encuentra_nada |  |

### test_dibujo.py — 26 declaraciones, 11 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 27 | función | _cuerpo |  |
| 34 | clase | Vecindario | Un archivo con muchos vecinos: el caso en que la vista se rompía. |
| 46 | método | Vecindario.escena |  |
| 50 | método | Vecindario.test_los_treinta_vecinos_estan |  |
| 56 | método | Vecindario.test_ninguna_tarjeta_se_pisa_con_otra | La comprobación que la vista de anillos no pasaba ni de lejos. |
| 67 | método | Vecindario.test_quien_depende_de_el_queda_a_un_lado_y_lo_suyo_al_otro |  |
| 75 | método | Vecindario.test_la_columna_se_parte_en_vez_de_crecer_sin_fin | Treinta tarjetas en una tira miden mil doscientos píxeles de alto. |
| 83 | método | Vecindario.test_la_vista_dice_de_que_lado_esta_cada_uno |  |
| 87 | método | Vecindario.test_sin_archivo_elegido_no_revienta |  |
| 91 | método | Vecindario.test_sin_archivo_elegido_el_hub_tiene_encuadre_sensato | `bounds()` no miraba `scene.hub`: sin nodos ni arcos ni marcos, una |
| 101 | método | Vecindario.test_un_archivo_que_no_existe_tampoco |  |
| 107 | clase | OtrasVistas |  |
| 116 | método | OtrasVistas.test_la_rama_pone_a_todos |  |
| 122 | método | OtrasVistas.test_las_capas_salen_ordenadas |  |
| 126 | método | OtrasVistas.test_todas_las_vistas_tienen_tamaño |  |
| 134 | clase | MapaConceptual | El mapa: la raíz al centro, un bloque compacto por carpeta. |
| 154 | método | MapaConceptual.test_la_raiz_es_el_nudo_y_no_una_tarjeta |  |
| 170 | método | MapaConceptual.test_quedarse_en_la_carpeta_es_casi_invisible | `a/uno.py` depende de `a/otro.py`: mismo bloque, de fondo. |
| 179 | método | MapaConceptual.test_cruzar_de_carpeta_se_ve | `b/dos.py` depende de `a/otro.py`: cruza de bloque, se enciende. |
| 190 | clase | SinRaizClara | Ningún archivo se llama `main`/`app`/`index`/etc: gana la conjetura. |
| 207 | método | SinRaizClara.test_gana_el_que_menos_depende_de_el_y_mas_arranca |  |
| 213 | clase | Resolucion | Cuánto se amplía una imagen exportada. |
| 216 | método | Resolucion.test_un_dibujo_pequeño_sale_al_maximo | Cuánto se amplía una imagen exportada.""" |
| 219 | método | Resolucion.test_un_dibujo_grande_baja_hasta_caber |  |

… y 2 más.

### test_estable.py — 16 declaraciones, 5 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 38 | función | _modulo |  |
| 46 | clase | Orden | Un proyecto con empates a propósito: capas con las mismas flechas. |
| 62 | método | Orden.test_las_aristas_del_dibujo_salen_ordenadas | Es la fuente de la rama y de las capas: si baila, bailan las dos. |
| 67 | método | Orden.test_la_tabla_de_capas_desempata_por_nombre | Con las mismas flechas, manda el nombre y no el azar. |
| 73 | método | Orden.test_el_camino_mas_corto_es_siempre_el_mismo |  |
| 80 | método | Orden.test_el_camino_empieza_y_acaba_donde_debe |  |
| 86 | método | Orden.test_las_carpetas_vecinas_salen_ordenadas |  |
| 93 | método | Orden.test_los_ciclos_salen_ordenados |  |
| 97 | método | Orden.test_las_violaciones_salen_ordenadas |  |
| 102 | método | Orden.test_dos_analisis_del_mismo_indice_dan_lo_mismo |  |
| 110 | clase | DibujoEstable |  |
| 113 | método | DibujoEstable.escenas |  |
| 126 | método | DibujoEstable.test_dibujar_dos_veces_da_el_mismo_dibujo |  |
| 136 | clase | IndiceReproducible | Indexar el mismo proyecto en dos intérpretes distintos. |
| 162 | método | IndiceReproducible.huella | Todo el índice, en el orden en que se escribió. |
| 178 | método | IndiceReproducible.test_dos_indexados_dan_la_misma_base |  |

### test_incremental.py — 14 declaraciones, 4 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 36 | función | huella | Todo lo que el índice sabe, en una cadena comparable. |
| 51 | clase | Incremental |  |
| 53 | método | Incremental.setUp |  |
| 58 | método | Incremental.tearDown |  |
| 61 | método | Incremental.test_la_primera_vez_no_reutiliza_nada |  |
| 64 | método | Incremental.test_la_segunda_vez_lo_reutiliza_todo |  |
| 69 | método | Incremental.test_el_indice_reutilizado_es_el_mismo_indice | Lo único que importa de verdad: que no cambie ni una fila. |
| 80 | método | Incremental.test_un_archivo_tocado_se_vuelve_a_leer |  |
| 98 | método | Incremental.test_un_archivo_nuevo_entra |  |
| 113 | método | Incremental.test_un_archivo_borrado_desaparece |  |
| 130 | método | Incremental.test_cambiar_el_escaner_tira_la_cache_entera | Sin esto, tocar una regla dejaría los veredictos viejos en pie. |
| 146 | método | Incremental.test_un_indice_de_antes_no_revienta | Una base sin la tabla de caché es la de la versión anterior. |
| 158 | método | Incremental.test_sin_indice_previo_no_hay_cache |  |
| 161 | método | Incremental.test_la_huella_del_escaner_es_estable |  |

### test_indexado.py — 28 declaraciones, 11 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 22 | clase | ProyectoPython |  |
| 67 | método | ProyectoPython.test_encuentra_todos_los_archivos | lo que el índice tiene que saber |
| 71 | método | ProyectoPython.test_el_import_relativo_resuelve_dentro_del_proyecto |  |
| 74 | método | ProyectoPython.test_el_import_que_sube_un_nivel_resuelve |  |
| 79 | método | ProyectoPython.test_el_import_de_un_paquete_a_secas_es_su_init |  |
| 82 | método | ProyectoPython.test_el_import_de_un_nombre_apunta_a_donde_vive | `from app.interfaz import Ventana` se dibuja hasta `ventana.py`. |
| 90 | método | ProyectoPython.test_el_paquete_no_se_enreda_con_los_suyos | `from . import modelo` no puede dibujar una flecha al `__init__.py`. |
| 99 | método | ProyectoPython.test_las_bibliotecas_se_quedan_fuera |  |
| 102 | método | ProyectoPython.test_ningun_import_de_dentro_cuenta_como_externo | El síntoma exacto del fallo que motivó todo esto. |
| 111 | método | ProyectoPython.test_el_grafo_estructural_no_esta_vacio | Un mapa en blanco no es un mapa optimista. |
| 116 | método | ProyectoPython.test_el_arranque_es_el_arranque | lo que se deduce |
| 119 | método | ProyectoPython.test_quien_depende_de_quien |  |
| 125 | método | ProyectoPython.test_las_capas_salen_del_uso_y_no_de_la_carpeta |  |
| 130 | método | ProyectoPython.test_la_descripcion_de_un_archivo_es_su_propio_comentario |  |
| 134 | método | ProyectoPython.test_los_metodos_cuelgan_de_su_clase |  |
| 139 | método | ProyectoPython.test_el_comentario_de_dentro_llega_al_simbolo |  |
| 143 | método | ProyectoPython.test_no_hay_ciclos_donde_no_los_hay |  |
| 147 | clase | ProyectoCpp | El camino de C++ entero: includes, símbolos y el `.vcxproj` que nombra. |
| 182 | método | ProyectoCpp.test_el_include_con_carpeta_resuelve |  |
| 185 | método | ProyectoCpp.test_el_include_relativo_hacia_arriba_resuelve |  |
| 189 | método | ProyectoCpp.test_la_cabecera_del_sistema_no_es_del_proyecto |  |
| 192 | método | ProyectoCpp.test_el_simbolo_ve_lo_que_el_include_no_dice | En C++ un tipo llega sin que nadie lo pida, y ahí sirve el símbolo. |
| 198 | método | ProyectoCpp.test_el_archivo_de_registro_nombra_archivos |  |
| 204 | método | ProyectoCpp.test_el_registro_no_es_codigo |  |

… y 4 más.

### test_mover.py — 23 declaraciones, 7 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 23 | clase | Aritmetica | Los mismos casos que `test_resolve.py`, invertidos. |
| 26 | método | Aritmetica.test_mismo_directorio_no_sube_nada | Los mismos casos que `test_resolve.py`, invertidos.""" |
| 30 | método | Aritmetica.test_un_nivel_de_diferencia |  |
| 35 | método | Aritmetica.test_sin_nada_en_comun_sube_todo_lo_de_origen |  |
| 39 | método | Aritmetica.test_new_dotted_es_el_inverso_de_un_punto | el mismo caso, para `.model` / `..model` de verdad |
| 44 | método | Aritmetica.test_new_dotted_es_el_inverso_de_dos_puntos | `..model` desde `chimera/core/scan/scanner.py` resuelve igual — |
| 50 | método | Aritmetica.test_new_dotted_con_dos_segmentos_de_resto |  |
| 53 | método | Aritmetica.test_new_dotted_subiendo_dos_niveles |  |
| 56 | método | Aritmetica.test_new_pathlike_mismo_directorio_lleva_punto_barra |  |
| 59 | método | Aritmetica.test_new_pathlike_sube_un_nivel |  |
| 62 | método | Aritmetica.test_route_quita_la_extension |  |
| 65 | método | Aritmetica.test_route_deja_igual_lo_que_no_tiene_extension |  |
| 69 | clase | PlanDeMover |  |
| 95 | método | PlanDeMover.test_rechaza_archivo_desconocido |  |
| 99 | método | PlanDeMover.test_rechaza_capa_vacia |  |
| 103 | método | PlanDeMover.test_rechaza_la_misma_capa |  |
| 107 | método | PlanDeMover.test_calcula_la_ruta_nueva |  |
| 112 | método | PlanDeMover.test_reescribe_el_import_relativo_de_quien_lo_usa |  |
| 120 | método | PlanDeMover.test_reescribe_el_propio_import_del_archivo_que_se_mueve | `core/util.py` importaba `.helper` como vecino; al mudarse a |
| 130 | método | PlanDeMover.test_el_import_absoluto_no_se_toca_solo | `from core.util import ayudar` no empieza por un punto ni por |
| 139 | método | PlanDeMover.test_no_escribe_nada_en_disco |  |
| 147 | clase | MoverAplicado | Aparte, con su propio proyecto: `apply_move` SÍ escribe y borra de |
| 164 | método | MoverAplicado.test_apply_move_mueve_el_archivo_y_reescribe_a_quien_lo_usa |  |

### test_nucleo.py — 22 declaraciones, 5 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 28 | clase | Blanqueado |  |
| 30 | método | Blanqueado.blanquear |  |
| 33 | método | Blanqueado.test_no_mueve_ni_una_posicion |  |
| 39 | método | Blanqueado.test_el_comentario_desaparece_pero_el_codigo_no |  |
| 44 | método | Blanqueado.test_una_cadena_no_se_come_el_resto_del_archivo | Un apóstrofo suelto se comía medio archivo cuando podía cruzar líneas. |
| 49 | método | Blanqueado.test_las_comillas_triples_van_antes_que_las_simples |  |
| 54 | método | Blanqueado.test_un_comentario_sin_cerrar_se_traga_el_resto | Es lo que hace el compilador, y por tanto la verdad. |
| 61 | función | grafo |  |
| 67 | clase | Grafo |  |
| 69 | método | Grafo.setUp | a → b → c → d,  y  e → c |
| 73 | método | Grafo.test_quien_depende_de_mi_por_anillos |  |
| 78 | método | Grafo.test_de_quien_dependo_yo |  |
| 81 | método | Grafo.test_el_alcance_completo_no_se_incluye_a_si_mismo |  |
| 84 | método | Grafo.test_el_camino_mas_corto_entre_dos |  |
| 87 | método | Grafo.test_no_hay_camino_donde_no_lo_hay |  |
| 90 | método | Grafo.test_la_profundidad_ordena_la_lectura |  |
| 97 | clase | Ciclos |  |
| 99 | método | Ciclos.test_una_pareja |  |
| 105 | método | Ciclos.test_un_enredo_de_tres | Lo que el diseño de parejas no veía y salía en el informe como limpio. |
| 111 | método | Ciclos.test_una_cadena_recta_no_es_un_ciclo |  |
| 114 | método | Ciclos.test_dos_enredos_separados_son_dos |  |
| 118 | método | Ciclos.test_una_cadena_muy_larga_no_revienta_el_interprete | Tarjan con pila propia: el límite es la memoria, no la recursión. |

### test_referencias.py — 25 declaraciones, 9 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 19 | clase | ProyectoReferencias |  |
| 60 | método | ProyectoReferencias.test_by_short_name_encuentra_las_dos_definiciones_sin_relacion | by_short_name |
| 65 | método | ProyectoReferencias.test_by_short_name_vacio_si_no_existe |  |
| 69 | método | ProyectoReferencias.test_find_references_cruza_archivos_para_un_dueno_unico | find_references: nombre sin ambigüedad, cruza archivos |
| 82 | método | ProyectoReferencias.test_find_references_no_necesita_archivo_de_partida_si_no_hay_ambiguedad | "" tampoco es ninguno de los definidores, pero como sólo hay UNO, no hace falta desempatar nada. |
| 89 | método | ProyectoReferencias.test_find_references_metodo_ambiguo_se_limita_a_su_propio_archivo | find_references: nombre ambiguo, se limita al archivo de partida |
| 95 | método | ProyectoReferencias.test_find_references_metodo_ambiguo_cambia_de_lado_segun_quien_pregunta |  |
| 100 | método | ProyectoReferencias.test_find_references_metodo_ambiguo_sin_archivo_de_partida_no_inventa |  |
| 105 | método | ProyectoReferencias.test_rename_plan_rechaza_nombre_nuevo_invalido | rename_plan: los frenos |
| 110 | método | ProyectoReferencias.test_rename_plan_rechaza_mismo_nombre |  |
| 114 | método | ProyectoReferencias.test_rename_plan_rechaza_nombre_demasiado_corto |  |
| 119 | método | ProyectoReferencias.test_rename_plan_rechaza_nombre_desconocido |  |
| 124 | método | ProyectoReferencias.test_rename_plan_metodo_ambiguo_sin_archivo_pide_ir_a_la_definicion |  |
| 129 | método | ProyectoReferencias.test_rename_plan_metodo_ambiguo_con_archivo_solo_toca_ese_archivo |  |
| 137 | método | ProyectoReferencias.test_rename_plan_cuenta_las_apariciones_correctas |  |
| 148 | método | ProyectoReferencias.test_rename_plan_avisa_si_el_nombre_nuevo_ya_existe |  |
| 153 | método | ProyectoReferencias.test_rename_plan_no_escribe_nada_en_disco |  |
| 160 | clase | RenombradoAplicado | Aparte, con su propio proyecto: `apply_rename` SÍ escribe en disco, y |
| 181 | método | RenombradoAplicado.test_apply_rename_escribe_y_el_nombre_viejo_deja_de_estar |  |
| 195 | clase | UsosPosibles | `possible_method_uses` — la conjetura declarada, aparte de todo lo |
| 227 | método | UsosPosibles.test_encuentra_el_uso_cruzando_de_archivo |  |
| 234 | método | UsosPosibles.test_la_propia_definicion_sale_aunque_no_se_construya_a_si_misma |  |
| 241 | método | UsosPosibles.test_esto_llega_donde_find_references_se_niega | La diferencia con el camino seguro: `find_references` no cruza |
| 251 | método | UsosPosibles.test_metodo_desconocido_sale_vacio |  |

… y 1 más.

### test_registro.py — 8 declaraciones, 3 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 29 | clase | Vigilante | `deep_stale()` recorre el árbol entero; `stale()` sólo la raíz. |
| 33 | método | Vigilante.setUpClass |  |
| 38 | método | Vigilante.tearDownClass |  |
| 41 | método | Vigilante._proyecto |  |
| 46 | método | Vigilante.test_recien_indexado_no_esta_tocado |  |
| 49 | método | Vigilante.test_tocar_un_archivo_dos_carpetas_por_debajo_se_nota | `a/b/hondo.py`: dos niveles más abajo de lo que mira `stale()`. |
| 59 | método | Vigilante.test_borrar_un_archivo_tambien_cuenta_aunque_nada_mas_cambie | El recuento de archivos no cuadra: eso también es «se ha tocado». |
| 64 | método | Vigilante.test_sin_indexar_nunca_esta_tocado |  |

### test_resolve.py — 36 declaraciones, 12 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 24 | clase | Python |  |
| 33 | método | Python.setUp |  |
| 36 | método | Python.resolver |  |
| 39 | método | Python.test_relativo_de_un_punto | `from .model import Edge` es el hermano de al lado. |
| 44 | método | Python.test_relativo_de_dos_puntos_sube_uno | `from ..model import x` desde `core/scan/` sale de `core/`. |
| 49 | método | Python.test_relativo_a_una_carpeta_es_su_init | `from ..langs import of` apunta al `__init__.py` del paquete. |
| 54 | método | Python.test_el_paquete_gana_al_lanzador_del_mismo_nombre | `from .. import __version__` desde dentro no habla del lanzador. |
| 64 | método | Python.test_un_punto_solo_es_el_paquete_de_uno |  |
| 68 | método | Python.test_nombre_colgado_de_su_modulo | `from . import command` deja el rastro `.command`, y eso sí existe. |
| 73 | método | Python.test_absoluto_punteado |  |
| 77 | método | Python.test_biblioteca_de_fuera_no_resuelve |  |
| 80 | método | Python.test_una_palabra_en_comun_no_basta | `import numpy.testing` no puede acabar en el `testing.py` de casa. |
| 89 | método | Python.test_un_simbolo_importado_de_fuera_no_es_un_archivo | `from dataclasses import field` deja `dataclasses.field`, y nada más. |
| 98 | método | Python.test_lo_que_no_existe_dentro_del_paquete_propio_tampoco |  |
| 102 | clase | Cpp | El caso que ya funcionaba.  Está aquí para que siga funcionando. |
| 111 | método | Cpp.test_include_con_carpeta_elige_la_carpeta |  |
| 115 | método | Cpp.test_include_ambiguo_prefiere_al_vecino | Dos `Theme.hpp`: gana el de la carpeta de quien lo incluye. |
| 122 | método | Cpp.test_include_relativo_hacia_arriba |  |
| 127 | método | Cpp.test_cabecera_del_sistema_no_resuelve |  |
| 131 | clase | JavaScript |  |
| 139 | método | JavaScript.test_relativo_sin_extension |  |
| 143 | método | JavaScript.test_relativo_con_extension |  |
| 147 | método | JavaScript.test_una_carpeta_es_su_indice |  |
| 151 | método | JavaScript.test_paquete_instalado_no_resuelve |  |

… y 12 más.

### test_riesgo.py — 7 declaraciones, 3 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 27 | clase | SinGit | Una carpeta cualquiera, sin `.git`: la respuesta es «no se sabe», |
| 31 | método | SinGit.test_una_carpeta_sin_git_no_revienta |  |
| 35 | método | SinGit.test_una_carpeta_que_no_existe_tampoco |  |
| 39 | clase | FormulaDelRiesgo | `risk_hotspots()` es una función pura: grafo real + churn inventado |
| 60 | método | FormulaDelRiesgo.test_el_que_mas_fan_in_y_mas_commits_tiene_gana |  |
| 68 | método | FormulaDelRiesgo.test_lo_que_no_tiene_historial_no_sale | Sin commits no hay señal que cruzar: no es riesgo, es silencio. |
| 75 | método | FormulaDelRiesgo.test_sin_historial_de_nadie_la_lista_sale_vacia |  |

### util.py — 9 declaraciones, 5 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 29 | función | escribir | Deja en el disco un árbol de archivos descrito como un diccionario. |
| 38 | función | hechos | `FileFacts` con lo justo para el que resuelve imports: la ruta. |
| 54 | función | resolver |  |
| 58 | clase | ProyectoTemporal | Una prueba que indexa un proyecto entero y luego le pregunta. |
| 64 | método | ProyectoTemporal.setUpClass |  |
| 73 | método | ProyectoTemporal.tearDownClass |  |
| 78 | método | ProyectoTemporal.aristas | preguntas cómodas sobre el índice |
| 84 | método | ProyectoTemporal.destinos | A qué archivos apunta `origen`, resueltos dentro del proyecto. |
| 89 | método | ProyectoTemporal.externos |  |

## render/   (6 archivos · 2.030 líneas)

6 archivos (3 de lógica, 2 de gráfico, 1 de otro). Zona lógica. La usan: ui, pruebas, cli. Depende de: core, core/analysis.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| render/__init__.py | otro | 21 | — |
| icons.py | gráfico | 431 | la tabla |
| layout.py | lógica | 619 | Cómo se elige el color de un nodo. |
| painter.py | gráfico | 454 | El repintado.**  Mover el ratón por encima del grafo cambia el énfasis, no la |
| scene.py | lógica | 303 | La localización.**  Encontrar qué nodo hay bajo el ratón recorriendo la lista |
| theme.py | lógica | 202 | Los colores del cromo: lo que no depende del proyecto que se mire.""" superficies, de la más honda a la más alta Negro puro de verdad —pedido tal cual |

### icons.py — 42 declaraciones, 8 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 30 | función | _line |  |
| 35 | función | _rect |  |
| 40 | función | _circle |  |
| 45 | función | _search | la tabla |
| 50 | función | _zoom_in | La lupa con un más dentro. |
| 65 | función | _zoom_out | La misma lupa con un menos: la única diferencia es la barra vertical. |
| 72 | función | _minus |  |
| 76 | función | _refresh |  |
| 84 | función | _folder |  |
| 94 | función | _file |  |
| 106 | función | _plus |  |
| 111 | función | _trash |  |
| 124 | función | _back |  |
| 130 | función | _forward |  |
| 136 | función | _more | Tres puntos: lo que no cupo, recogido en un sitio en vez de cortado. |
| 142 | función | _eye | El ojo del panel colapsable: mismo dibujo tanto para abrir como para |
| 152 | función | _close |  |
| 157 | función | _pin |  |
| 163 | función | _copy |  |
| 172 | función | _image |  |
| 182 | función | _save |  |
| 193 | función | _settings |  |
| 202 | función | _layers |  |
| 216 | función | _tree |  |

… y 18 más.

### layout.py — 17 declaraciones, 6 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 41 | clase | ColorScheme | Cómo se elige el color de un nodo. |
| 49 | método | ColorScheme.__init__ |  |
| 55 | método | ColorScheme.of |  |
| 65 | método | ColorScheme.group |  |
| 83 | función | concept_map | Todo el proyecto como un mapa: el arranque en el centro, una carpeta |
| 202 | función | _orbit_link |  |
| 223 | función | layers |  |
| 277 | función | _card_link |  |
| 298 | función | neighbourhood |  |
| 372 | función | _headings |  |
| 403 | función | _rings | Los vecinos por distancia, siguiendo la relación en un solo sentido. |
| 426 | función | _side |  |
| 469 | función | _chunks | Reparte en columnas del mismo alto en vez de llenar la primera. |
| 484 | función | weight_map | 4 · el mapa de peso, recursivo |
| 507 | función | _place |  |
| 552 | función | _squarify |  |
| 599 | función | _worst | La peor proporción de la fila: cuanto más cerca de 1, más cuadrada. |

### painter.py — 17 declaraciones, 10 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 71 | clase | EmphasisStyle | Cómo se ve un elemento según el papel que juega en la mirada actual. |
| 96 | clase | ScenePainter | Dibuja escenas.  Se crea una vez y se reutiliza en cada fotograma. |
| 99 | método | ScenePainter.__init__ | Dibuja escenas.  Se crea una vez y se reutiliza en cada fotograma.""" |
| 106 | método | ScenePainter.color | cachés |
| 115 | método | ScenePainter.lang_icon | El icono del lenguaje, o None si no hay uno para pintar. |
| 133 | método | ScenePainter.font |  |
| 143 | método | ScenePainter.metrics |  |
| 152 | método | ScenePainter.paint | entrada |
| 179 | método | ScenePainter._frame | piezas |
| 185 | método | ScenePainter._link |  |
| 211 | método | ScenePainter._branch | El tronco y las ramitas que cuelgan de cada carpeta. |
| 228 | método | ScenePainter._arrow |  |
| 244 | método | ScenePainter._card |  |
| 284 | método | ScenePainter._hub | El nudo central: el arranque del programa. |
| 340 | método | ScenePainter._label |  |
| 390 | función | best_scale | Cuánto se puede ampliar esta escena sin pasarse del presupuesto. |
| 405 | función | render_to_image |  |

### scene.py — 20 declaraciones, 12 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 29 | clase | NodeShape |  |
| 34 | clase | Emphasis | Cómo se está mirando ahora mismo un elemento. |
| 53 | clase | Node |  |
| 71 | método | Node.left |  |
| 77 | método | Node.top |  |
| 82 | método | Node.hit_radius | Cuánto margen se le da al ratón para acertarle. |
| 97 | clase | Link |  |
| 117 | clase | Frame | Un rectángulo de agrupación: el contorno de una carpeta en el mapa de peso. |
| 135 | clase | Label |  |
| 148 | clase | Scene | Un dibujo completo, con su índice espacial. |
| 165 | método | Scene.add_node | construcción |
| 170 | método | Scene.add_link |  |
| 174 | método | Scene.index | Prepara la cuadrícula y las listas de adyacencia. |
| 193 | método | Scene.node | consulta |
| 196 | método | Scene.links_of |  |
| 199 | método | Scene.at | El nodo bajo un punto, mirando sólo la celda que le toca. |
| 216 | método | Scene.bounds | El rectángulo que lo contiene todo: (x, y, ancho, alto). |
| 261 | método | Scene.clear_emphasis | énfasis |
| 268 | método | Scene.spotlight | Enciende las conexiones de un archivo y apaga el resto. |
| 296 | función | _cells | Las celdas que toca un círculo, para meterlo en todas. |

### theme.py — 7 declaraciones, 6 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 28 | clase | Palette | Los colores del cromo: lo que no depende del proyecto que se mire. |
| 73 | método | Palette.as_dict |  |
| 78 | clase | Typography | Dos familias y una escala.  Ni una más. |
| 98 | clase | Metrics | Espaciado, radios y tiempos. |
| 147 | función | categorical_palette | `n` colores para carpetas sin que ninguna repita el color de otra. |
| 172 | clase | Theme | La paleta completa, lista para dársela a la ventana o al pintor. |
| 194 | función | with_alpha | El mismo color con transparencia, en el formato `#AARRGGBB` de Qt. |

## report/   (5 archivos · 1.275 líneas)

5 archivos (5 de lógica). Zona lógica. La usan: cli, ui. Depende de: core, core/analysis, core/store.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| report/__init__.py | lógica | 28 | — |
| blocks.py | lógica | 165 | Cualquier cosa que un informe puede contener.""" |
| markdown.py | lógica | 120 | Convierte un informe en Markdown de GitHub.""" |
| reports.py | lógica | 776 | Miles con punto.  En una función porque hacerlo con un reemplazo sobre la |
| text.py | lógica | 186 | Convierte un informe en texto plano alineado.""" |

### report/__init__.py — 2 declaraciones, 0 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 17 | función | as_text |  |
| 21 | función | as_markdown |  |

### blocks.py — 24 declaraciones, 13 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 24 | clase | Block | Cualquier cosa que un informe puede contener. |
| 27 | método | Block.accept | Cualquier cosa que un informe puede contener.""" |
| 30 | clase | Renderer | Quien sabe convertir bloques en algo que se lee. |
| 33 | método | Renderer.paragraph | Quien sabe convertir bloques en algo que se lee.""" |
| 34 | método | Renderer.table |  |
| 35 | método | Renderer.bullets |  |
| 36 | método | Renderer.fields |  |
| 37 | método | Renderer.note |  |
| 38 | método | Renderer.tree |  |
| 39 | método | Renderer.section |  |
| 43 | clase | Paragraph | Texto corrido.  Explica; no enumera. |
| 53 | clase | Table | Filas con cabecera.  `align` dice qué columnas van a la derecha. |
| 64 | método | Table.alignment |  |
| 69 | clase | Bullets | Una lista.  `limit` recorta y DICE cuánto se ha dejado fuera, porque |
| 80 | método | Bullets.visible |  |
| 87 | clase | Fields | Pares nombre/valor: la ficha de algo. |
| 97 | clase | Note | Un aviso.  `tone` no pinta: dice de qué tipo es lo que se está diciendo. |
| 108 | clase | TreeItem | Un nodo del árbol.  Se dibuja recursivamente. |
| 118 | clase | Tree | Una jerarquía.  El único bloque que no es plano, y por eso existe. |
| 128 | clase | Section | Un apartado con título.  Puede contener otros apartados: la anidación es |
| 138 | método | Section.add |  |
| 147 | clase | Document | El informe entero. |
| 159 | método | Document.render |  |
| 163 | clase | DocumentRenderer |  |

### markdown.py — 13 declaraciones, 4 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 25 | clase | MarkdownRenderer | Convierte un informe en Markdown de GitHub. |
| 28 | método | MarkdownRenderer.__init__ | Convierte un informe en Markdown de GitHub.""" |
| 32 | método | MarkdownRenderer.render |  |
| 44 | método | MarkdownRenderer.section | bloques |
| 54 | método | MarkdownRenderer.paragraph |  |
| 58 | método | MarkdownRenderer.fields |  |
| 65 | método | MarkdownRenderer.bullets |  |
| 77 | método | MarkdownRenderer.table |  |
| 92 | método | MarkdownRenderer.note |  |
| 96 | método | MarkdownRenderer.tree |  |
| 103 | método | MarkdownRenderer._tree_item |  |
| 111 | método | MarkdownRenderer._line |  |
| 117 | función | _escape | Una barra vertical dentro de una celda parte la tabla en dos. |

### reports.py — 23 declaraciones, 15 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 43 | función | num | Miles con punto.  En una función porque hacerlo con un reemplazo sobre la |
| 49 | función | _pct |  |
| 54 | función | overview_report | 1 · el proyecto de un vistazo |
| 113 | función | _add_warnings |  |
| 147 | función | file_report | 2 · la ficha de un archivo |
| 179 | función | _add_definitions |  |
| 199 | función | _add_dependencies |  |
| 239 | función | inside_report | 3 · qué hay dentro |
| 289 | función | impact_report | 4 · el alcance de un cambio |
| 331 | función | flow_report | 5 · el flujo, aguas arriba y abajo |
| 370 | función | new_report | 6 · crear y borrar |
| 392 | función | delete_report |  |
| 416 | función | conventions_report | 7 · convenciones |
| 457 | función | layers_report | 8 · capas, ciclos y violaciones |
| 501 | función | cycles_report | Los mismos grupos enredados que ya aparecían dentro de «Capas», |
| 511 | función | _add_cycles |  |
| 541 | función | structure_report | 9 · la estructura, recursiva |
| 600 | función | _folder_item | Una carpeta y todo lo que cuelga de ella. |
| 626 | función | readme | 10 · el README completo |
| 676 | función | _add_leftovers |  |
| 706 | función | symbol_report | 11 · dónde vive un nombre |
| 724 | función | risk_report | 12 · dónde se concentra el riesgo |
| 770 | función | _missing |  |

### text.py — 16 declaraciones, 8 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 22 | clase | TextRenderer | Convierte un informe en texto plano alineado. |
| 25 | método | TextRenderer.__init__ | Convierte un informe en texto plano alineado.""" |
| 31 | método | TextRenderer.render | entrada |
| 43 | método | TextRenderer.section | bloques |
| 54 | método | TextRenderer.paragraph |  |
| 59 | método | TextRenderer.fields |  |
| 67 | método | TextRenderer.bullets |  |
| 79 | método | TextRenderer.table |  |
| 98 | método | TextRenderer.note |  |
| 106 | método | TextRenderer.tree |  |
| 111 | método | TextRenderer._tree_item | Dibuja una rama y se llama a sí misma para las de abajo. |
| 127 | método | TextRenderer._line | utilidades |
| 136 | función | _fit | Reparte el ancho disponible entre las columnas. |
| 161 | función | _clip |  |
| 167 | función | _pad |  |
| 171 | función | _wrap | Corta por palabras.  Sin `textwrap` porque hace falta respetar los saltos |

## ui/   (8 archivos · 2.771 líneas)

8 archivos (6 de gráfico, 1 de otro, 1 de lógica). Zona gráfica. La usan: cli. Depende de: render, core, core/langs.

| archivo | papel | líneas | qué dice de sí mismo |
|---|---|---:|---|
| ui/__init__.py | otro | 6 | La ventana.  Todo lo que importa Qt vive de esta puerta hacia dentro.""" |
| app.py | gráfico | 99 | Los errores de QML no se pueden tragar.**  Un archivo `.qml` con una errata |
| bridge.py | lógica | 1.573 | Indexar no bloquea la ventana.**  Un proyecto grande son varios segundos, y |
| graphitem.py | gráfico | 310 | Lo que se repinta y cuándo.**  Mover el ratón por encima del grafo dispara un |
| highlighter.py | gráfico | 434 | Por qué `QSyntaxHighlighter` y no HTML a mano.**  Un editor de verdad |
| iconprovider.py | gráfico | 47 | Dibuja los iconos que pide el QML, del color que se le indique.""" |
| models.py | gráfico | 169 | Los archivos del proyecto, filtrables.""" |
| terminal.py | gráfico | 133 | Por qué un hilo aparte.**  `PtyProcess.read()` bloquea hasta que hay algo |

### app.py — 2 declaraciones, 2 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 45 | función | run | Abre la ventana sobre un proyecto.  Devuelve el código de salida. |
| 88 | función | _window_icon | El icono de la ventana y de la barra de tareas: el emblema propio. |

### bridge.py — 121 declaraciones, 54 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 81 | clase | _IndexWorker | indexar sin congelar la ventana |
| 91 | método | _IndexWorker.__init__ |  |
| 98 | método | _IndexWorker.run |  |
| 127 | clase | Session | El proyecto abierto ahora mismo, y los últimos que lo estuvieron. |
| 150 | método | Session.view |  |
| 155 | método | Session.name |  |
| 158 | método | Session.open |  |
| 171 | método | Session.drop | Suelta un proyecto concreto: su índice acaba de dejar de valer. |
| 186 | método | Session.close |  |
| 191 | método | Session._touch |  |
| 196 | método | Session._trim |  |
| 209 | clase | ProjectsBridge | proyectos |
| 240 | método | ProjectsBridge._get_names | propiedades |
| 245 | método | ProjectsBridge._get_details |  |
| 262 | método | ProjectsBridge._get_current |  |
| 267 | método | ProjectsBridge._get_busy |  |
| 272 | método | ProjectsBridge._get_status |  |
| 277 | método | ProjectsBridge._set_status |  |
| 293 | método | ProjectsBridge.add |  |
| 301 | método | ProjectsBridge.reindex |  |
| 314 | método | ProjectsBridge.forget |  |
| 328 | método | ProjectsBridge._start |  |
| 354 | método | ProjectsBridge._watch_tick | Cada `WATCH_INTERVAL_MS`: ¿el proyecto abierto ha cambiado solo? |
| 371 | método | ProjectsBridge._done |  |

… y 97 más.

### graphitem.py — 30 declaraciones, 10 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 39 | clase | GraphItem | El lienzo del grafo: pinta una escena y traduce el ratón a rutas. |
| 49 | método | GraphItem.__init__ |  |
| 86 | método | GraphItem.set_scene | la escena |
| 95 | método | GraphItem.scene |  |
| 99 | método | GraphItem.paint | pintar |
| 111 | método | GraphItem.to_scene | coordenadas |
| 115 | método | GraphItem._node_at |  |
| 123 | método | GraphItem.fit | Encaja la escena entera en la ventana, con aire alrededor. |
| 134 | método | GraphItem._fit_for |  |
| 151 | método | GraphItem.centre_on | Lleva un archivo al centro sin cambiar la ampliación. |
| 164 | método | GraphItem.zoom_by |  |
| 167 | método | GraphItem._zoom_at | Amplía dejando quieto el punto que hay bajo el cursor. |
| 181 | método | GraphItem._apply_view |  |
| 186 | método | GraphItem._animate_to |  |
| 203 | método | GraphItem._refresh_spotlight | énfasis |
| 213 | método | GraphItem.select |  |
| 218 | método | GraphItem.set_anchor |  |
| 222 | método | GraphItem.selected |  |
| 225 | método | GraphItem.anchor |  |
| 229 | método | GraphItem.hoverMoveEvent | ratón |
| 238 | método | GraphItem.hoverLeaveEvent |  |
| 245 | método | GraphItem.mousePressEvent |  |
| 258 | método | GraphItem.mouseMoveEvent |  |
| 267 | método | GraphItem.mouseReleaseEvent |  |

… y 6 más.

### highlighter.py — 24 declaraciones, 5 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 146 | función | _format |  |
| 154 | función | _pattern |  |
| 163 | clase | CodeHighlighter | Se declara como hijo de un `TextArea` en QML y se le pasan dos cosas: |
| 187 | método | CodeHighlighter.__init__ |  |
| 217 | método | CodeHighlighter._set_document | propiedades QML |
| 223 | método | CodeHighlighter.applyLineSpacing | El espacio entre líneas, sin `TextEdit.lineHeight`. |
| 252 | método | CodeHighlighter._get_language |  |
| 255 | método | CodeHighlighter._set_language |  |
| 271 | método | CodeHighlighter._get_conditional_color | Cinco colores personalizables, cinco pares getter/setter del mismo patrón: guardan el hex tal cual (para devolverlo a QML sin más) |
| 274 | método | CodeHighlighter._set_conditional_color |  |
| 283 | método | CodeHighlighter._get_keyword_color |  |
| 286 | método | CodeHighlighter._set_keyword_color |  |
| 295 | método | CodeHighlighter._get_comment_color |  |
| 298 | método | CodeHighlighter._set_comment_color |  |
| 307 | método | CodeHighlighter._get_string_color |  |
| 310 | método | CodeHighlighter._set_string_color |  |
| 319 | método | CodeHighlighter._get_number_color |  |
| 322 | método | CodeHighlighter._set_number_color |  |
| 331 | método | CodeHighlighter._get_function_color |  |
| 334 | método | CodeHighlighter._set_function_color |  |
| 343 | método | CodeHighlighter._get_decorator_color |  |
| 346 | método | CodeHighlighter._set_decorator_color |  |
| 355 | método | CodeHighlighter._classify |  |
| 371 | método | CodeHighlighter.highlightBlock | el color en sí : Un comentario de bloque o una cadena triple pueden seguir abiertos : varias líneas después de donde empezaron —un |

### iconprovider.py — 3 declaraciones, 2 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 25 | clase | IconProvider | Dibuja los iconos que pide el QML, del color que se le indique. |
| 28 | método | IconProvider.__init__ | Dibuja los iconos que pide el QML, del color que se le indique.""" |
| 32 | método | IconProvider.requestImage |  |

### models.py — 15 declaraciones, 3 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 24 | clase | FileListModel | Los archivos del proyecto, filtrables. |
| 39 | método | FileListModel.__init__ |  |
| 48 | método | FileListModel.load | datos |
| 56 | método | FileListModel.rowCount |  |
| 59 | método | FileListModel.roleNames |  |
| 72 | método | FileListModel.data |  |
| 100 | método | FileListModel.setQuery |  |
| 108 | método | FileListModel.setRoleFilter |  |
| 114 | método | FileListModel._refilter |  |
| 120 | método | FileListModel._apply |  |
| 138 | método | FileListModel.indexOf |  |
| 145 | método | FileListModel.pathAt |  |
| 150 | método | FileListModel._get_count |  |
| 153 | método | FileListModel._get_total |  |
| 162 | función | role_options | Los papeles para el desplegable, con su color. |

### terminal.py — 8 declaraciones, 2 documentadas

| línea | qué es | nombre | para qué |
|---:|---|---|---|
| 37 | función | _default_shell | `pwsh` (PowerShell 7) o, si no está, `powershell.exe` —la que trae |
| 61 | clase | TerminalSession | Una consola.  `start()` la abre, `write()` le manda teclas, |
| 68 | método | TerminalSession.__init__ |  |
| 74 | método | TerminalSession.start |  |
| 96 | método | TerminalSession._read_loop |  |
| 110 | método | TerminalSession.write |  |
| 118 | método | TerminalSession.resize |  |
| 126 | método | TerminalSession.stop |  |

## Cómo se regenera

`python chimera.py readme` — un README a mano envejece en semanas; éste se rehace en un segundo.
