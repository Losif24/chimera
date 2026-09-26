# sesion.R — lo que Chimera R pone en cada sesión de R (llega como R_PROFILE_USER).
#
# La consola es el Rterm de siempre dentro de la terminal de Chimera. Esto le añade
# un canal con la ventana: al acabar cada orden se escribe `estado.json` en la carpeta
# de la sesión (objetos, gráficas, peticiones) y la ventana lo lee; lo que la ventana
# pregunta después (páginas de datos, una gráfica a otro tamaño, paquetes) lo contesta
# el servidor de ayuda del propio R, en /custom/chimera/…, cuando R está libre.

local({
    carpeta <- Sys.getenv("CHIMERA_R_SESION")
    if (!nzchar(carpeta) || !dir.exists(carpeta)) return(invisible())

    # Sustituye al .Rprofile del usuario: se carga igual que lo haría R.
    propio <- if (file.exists(".Rprofile")) ".Rprofile" else path.expand("~/.Rprofile")
    if (file.exists(propio)) try(sys.source(propio, envir = globalenv()), silent = FALSE)

    ch <- new.env(parent = globalenv())
    ch$carpeta <- carpeta
    ch$n <- 0L
    ch$graficas <- list()          # [[id]] = recordedplot
    ch$orden <- character()        # ids de gráficas, en orden
    ch$ultima <- NULL
    ch$siguiente <- 0L
    ch$peticiones <- list()
    ch$vistos <- new.env()         # lo abierto con View(): id → objeto
    ch$vistas <- 0L
    ch$ordenes <- list()           # el orden de filas pedido por el visor de datos

    ruta <- function(...) file.path(carpeta, ...)
    # auto_unbox deja un vector de UNO como valor suelto: las listas que lo son van con I().
    json <- function(x) jsonlite::toJSON(x, auto_unbox = TRUE, null = "null", na = "null", digits = NA)

    escribir <- function(nombre, x) {
        # Por un temporal: la ventana nunca lee un JSON a medio escribir.
        tmp <- ruta(paste0(nombre, ".tmp"))
        writeLines(json(x), tmp, useBytes = TRUE)
        file.rename(tmp, ruta(nombre))
    }

    tamano <- function() {
        t <- tryCatch(jsonlite::fromJSON(ruta("tamano.json")), error = function(e) NULL)
        if (is.null(t)) list(ancho = 720, alto = 480, escala = 1) else t
    }

    # ── las gráficas: se dibujan en un dispositivo sin archivo y se copian a PNG ──
    options(device = function(...) {
        t <- tamano()
        grDevices::pdf(NULL, width = t$ancho / 96, height = t$alto / 96)
        grDevices::dev.control("enable")
    })

    png_de <- function(p, archivo, ancho, alto, escala) {
        antes <- grDevices::dev.cur()
        grDevices::png(archivo, width = round(ancho * escala), height = round(alto * escala),
                       res = 96 * escala, type = "cairo", bg = "white")
        ok <- tryCatch({ grDevices::replayPlot(p); TRUE }, error = function(e) FALSE)
        grDevices::dev.off()
        if (antes > 1) grDevices::dev.set(antes)
        ok
    }

    # Si la nueva sólo añade a la anterior (plot y luego lines), es la misma página.
    encima_de <- function(antes, ahora) {
        if (is.null(antes)) return(FALSE)
        la <- length(antes[[1]]); lh <- length(ahora[[1]])
        lh >= la && la > 0 && identical(ahora[[1]][seq_len(la)], antes[[1]][seq_len(la)])
    }

    capturar <- function() {
        if (grDevices::dev.cur() <= 1) return(invisible())
        p <- tryCatch(grDevices::recordPlot(), error = function(e) NULL)
        if (is.null(p) || length(p[[1]]) == 0 || identical(p, ch$ultima)) return(invisible())
        if (encima_de(ch$ultima, p) && length(ch$orden)) {
            id <- ch$orden[length(ch$orden)]
        } else {
            ch$siguiente <- ch$siguiente + 1L
            id <- as.character(ch$siguiente)
            ch$orden <- c(ch$orden, id)
            if (length(ch$orden) > 60) {             # las más viejas se olvidan
                ch$graficas[[ch$orden[1]]] <- NULL
                ch$orden <- ch$orden[-1]
            }
        }
        ch$graficas[[id]] <- p
        ch$ultima <- p
        t <- tamano()
        dir.create(ruta("graficas"), showWarnings = FALSE)
        archivo <- ruta("graficas", sprintf("%s-%d.png", id, ch$n))
        png_de(p, archivo, t$ancho, t$alto, t$escala)
        ch$peticiones[[length(ch$peticiones) + 1]] <- list(tipo = "grafica", id = id, archivo = archivo)
    }

    # ── los objetos del entorno global ───────────────────────────────────────────
    resumen <- function(x) {
        if (is.data.frame(x)) return(sprintf("%d obs. de %d variables", nrow(x), ncol(x)))
        if (is.function(x)) return(paste(deparse(args(x))[1], collapse = ""))
        if (is.environment(x)) return("<entorno>")
        d <- dim(x)
        if (!is.null(d)) return(sprintf("%s [%s]", typeof(x), paste(d, collapse = " × ")))
        if (is.atomic(x) && length(x) <= 12 && !is.null(x)) {
            v <- if (is.character(x)) encodeString(x, quote = "\"") else format(x, digits = 6, trim = TRUE)
            txt <- paste(v, collapse = " ")
            return(if (nchar(txt) > 160) paste0(substr(txt, 1, 157), "…") else txt)
        }
        s <- tryCatch(utils::capture.output(utils::str(x, max.level = 0, give.attr = FALSE, vec.len = 3)),
                      error = function(e) class(x)[1])
        txt <- sub("^\\s+", "", s[1])
        if (nchar(txt) > 160) paste0(substr(txt, 1, 157), "…") else txt
    }

    objetos <- function() {
        nombres <- ls(globalenv())
        if (length(nombres) > 400) nombres <- nombres[seq_len(400)]
        lapply(nombres, function(n) {
            if (bindingIsActive(n, globalenv())) return(list(nombre = n, clase = "activa", grupo = "valores",
                                                             resumen = "<enlace activo>", tamano = ""))
            x <- get(n, envir = globalenv())
            grupo <- if (is.function(x)) "funciones"
                     else if (is.data.frame(x) || is.matrix(x) || is.list(x)) "datos" else "valores"
            tam <- tryCatch(format(utils::object.size(x), units = "auto", standard = "SI"), error = function(e) "")
            list(nombre = n, clase = class(x)[1], grupo = grupo, resumen = resumen(x), tamano = tam,
                 filas = if (is.data.frame(x) || is.matrix(x)) nrow(x) else NULL,
                 tabla = is.data.frame(x) || is.matrix(x) || (is.atomic(x) && length(x) > 1))
        })
    }

    avisar <- function(fin = "ok", mensaje = "") {
        ch$n <- ch$n + 1L
        ch$ordenes <- list()               # los objetos pueden haber cambiado
        escribir("estado.json", list(
            n = ch$n, fin = fin, mensaje = mensaje, carpeta = normalizePath(getwd(), "/", FALSE),
            objetos = objetos(), graficas = I(ch$orden), peticiones = ch$peticiones))
        ch$peticiones <- list()
        # El historial de la consola (↑) sigue ahí la próxima vez; R sólo lo guarda al salir con --save.
        historial <- Sys.getenv("R_HISTFILE")
        if (nzchar(historial)) try(utils::savehistory(historial), silent = TRUE)
    }

    # Tras cada orden que termina bien…
    addTaskCallback(function(expr, value, ok, visible) {
        tryCatch({ capturar(); avisar("ok") }, error = function(e) NULL)
        TRUE
    }, name = "chimera")
    # …y tras las que fallan o se cortan con Ctrl+C (ahí el callback no se llama). Con
    # `interrupt` puesto, R ya no pasa por `error` al cortar.
    options(interrupt = function() tryCatch(avisar("interrumpida"), error = function(e) NULL))
    options(error = function() tryCatch({ capturar(); avisar("error", geterrmessage()) },
                                        error = function(e) NULL))

    # ── lo que pide R a la ventana ───────────────────────────────────────────────
    ch$pedir <- function(p) ch$peticiones[[length(ch$peticiones) + 1]] <- p
    # La ayuda de `?algo` se abre en la ventana, no en el navegador.
    options(help_type = "html", browser = function(url, ...) ch$pedir(list(tipo = "ayuda", url = url)))

    # `View()` abre la tabla en la ventana. Va en «tools:chimera», delante de utils (como
    # hace RStudio); utils se adjunta DESPUÉS de este perfil, así que se espera a que llegue.
    ver <- function(x, title) {
        if (missing(title)) title <- paste(deparse(substitute(x))[1], collapse = "")
        ch$vistas <- ch$vistas + 1L
        id <- paste0("v", ch$vistas)
        assign(id, x, envir = ch$vistos)
        ch$pedir(list(tipo = "ver", id = id, titulo = title))
        invisible()
    }
    poner_herramientas <- function(...) {
        if ("tools:chimera" %in% search()) return(invisible())
        assign("View", ver, envir = attach(NULL, name = "tools:chimera"))
    }
    if ("package:utils" %in% search()) poner_herramientas()
    else setHook(packageEvent("utils", "attach"), poner_herramientas)

    # ── lo que pregunta la ventana (cuando R está libre) ─────────────────────────
    como_tabla <- function(x) {
        if (is.data.frame(x)) return(x)
        if (is.matrix(x)) { d <- as.data.frame(x, stringsAsFactors = FALSE)
                            if (is.null(colnames(x))) names(d) <- paste0("V", seq_len(ncol(d))); return(d) }
        if (is.atomic(x)) return(data.frame(valor = x, stringsAsFactors = FALSE))
        if (is.list(x)) return(data.frame(nombre = if (is.null(names(x))) as.character(seq_along(x)) else names(x),
                                          valor = vapply(x, resumen, ""), stringsAsFactors = FALSE))
        data.frame(valor = resumen(x))
    }
    objeto <- function(id) {
        if (startsWith(id, "global:")) get(substring(id, 8), envir = globalenv())
        else get(id, envir = ch$vistos)
    }
    texto_col <- function(v) {
        if (is.factor(v)) v <- as.character(v)
        if (inherits(v, c("Date", "POSIXt"))) v <- format(v)
        if (is.list(v)) return(vapply(v, function(e) resumen(e), ""))
        r <- if (is.numeric(v)) format(v, digits = 15, trim = TRUE, scientific = 8) else as.character(v)
        r[is.na(v)] <- NA
        r
    }
    tipo_col <- function(v) if (is.factor(v)) "factor" else if (inherits(v, "Date")) "fecha"
                            else if (inherits(v, "POSIXt")) "fecha y hora" else class(v)[1]

    responder <- function(que, q) {
        switch(que,
            ping = list(ok = TRUE, n = ch$n),
            datos = {
                d <- como_tabla(objeto(q$id))
                desde <- max(0L, as.integer(q$desde)); n <- min(2000L, max(1L, as.integer(q$n)))
                # Ordenada por una columna (la del clic en la cabecera): el orden se calcula una vez.
                col <- if (is.null(q$orden)) 0L else as.integer(q$orden)
                orden <- seq_len(nrow(d))
                if (col >= 1L && col <= ncol(d)) {
                    clave <- paste(q$id, col, q$desc)
                    if (is.null(ch$ordenes[[clave]]))
                        ch$ordenes[[clave]] <- order(d[[col]], decreasing = identical(q$desc, "1"), na.last = TRUE)
                    orden <- ch$ordenes[[clave]]
                }
                filas <- orden[seq_along(orden) > desde & seq_along(orden) <= desde + n]
                trozo <- d[filas, , drop = FALSE]
                cols <- lapply(trozo, texto_col)
                list(total = nrow(d), desde = desde,
                     columnas = lapply(seq_along(d), function(i) list(nombre = names(d)[i], tipo = tipo_col(d[[i]]))),
                     filas = if (length(filas)) lapply(seq_along(filas), function(f) unname(lapply(cols, `[`, f))) else list(),
                     # Los nombres de fila sólo si son de verdad (los de mtcars), no 1, 2, 3…
                     nombres = if (.row_names_info(d) > 0) I(rownames(d)[filas]) else NULL)
            },
            paquetes = {
                ip <- utils::installed.packages(fields = "Title")
                cargados <- sub("^package:", "", grep("^package:", search(), value = TRUE))
                lapply(seq_len(nrow(ip)), function(i) list(
                    nombre = ip[i, "Package"], version = ip[i, "Version"], titulo = ip[i, "Title"],
                    base = !is.na(ip[i, "Priority"]), serie = ip[i, "LibPath"] == .Library,
                    biblioteca = ip[i, "LibPath"], cargado = ip[i, "Package"] %in% cargados))
            },
            # Lo que completa la consola con el tabulador, para el editor.
            completar = {
                linea <- if (is.null(q$linea)) "" else q$linea
                utils:::.assignLinebuffer(linea)
                utils:::.assignEnd(nchar(linea))
                token <- utils:::.guessTokenFromLine()
                utils:::.completeToken()
                list(token = token, opciones = I(head(utils:::.retrieveCompletions(), 40)))
            },
            stop("no sé contestar a «", que, "»"))
    }

    manejador <- function(path, query, ...) {
        que <- sub("^/custom/chimera/", "", path)
        q <- as.list(query)
        if (que == "grafica") {
            p <- ch$graficas[[q$id]]
            if (is.null(p)) return(list(payload = "no existe", "content-type" = "text/plain", "status code" = 404L))
            archivo <- tempfile(fileext = ".png")
            png_de(p, archivo, as.numeric(q$ancho), as.numeric(q$alto), as.numeric(if (is.null(q$escala)) 1 else q$escala))
            bytes <- readBin(archivo, "raw", file.size(archivo))
            unlink(archivo)
            return(list(payload = bytes, "content-type" = "image/png"))
        }
        r <- tryCatch(responder(que, q), error = function(e) list(error = conditionMessage(e)))
        list(payload = enc2utf8(as.character(json(r))), "content-type" = "application/json; charset=utf-8")
    }
    assign("chimera", manejador, envir = tools:::.httpd.handlers.env)
    puerto <- suppressMessages(tools::startDynamicHelp(NA))

    escribir("sesion.json", list(
        puerto = puerto, pid = Sys.getpid(), r = paste(R.version$major, R.version$minor, sep = "."),
        biblioteca = .libPaths()[1]))
    cat(sprintf("\033[90mChimera R · R %s.%s · %s\033[0m\n", R.version$major, R.version$minor,
                normalizePath(getwd(), "\\", FALSE)))
    avisar("inicio")
})
