// DbCifras.js — cómo se escriben las cifras en todo el área de bases de datos.
//
// Antes cada vista tenía su copia de «número con miles», «porcentaje» y «tamaño en
// bytes»; ahora todas usan éstas y escriben igual.
.pragma library

//: 12345 → «12.345». Sin dato → «—».
function numero(n) {
    return n === null || n === undefined ? "—" : Number(n).toLocaleString(Qt.locale("es_CO"), "f", 0);
}

//: «1 fila» / «12.345 filas».
function filas(n) {
    return n === 1 ? "1 fila" : numero(n) + " filas";
}

//: Parte de un total: «0 %», «<1 %», «37 %».
function porcentaje(parte, total) {
    if (!total || !parte) return "0 %";
    var p = 100 * parte / total;
    return p < 1 ? "<1 %" : Math.round(p) + " %";
}

//: Bytes legibles: «512 B», «3,4 MB», «120 GB». Admite negativos (lo que creció o menguó).
function tamano(b) {
    if (b === null || b === undefined) return "—";
    var signo = b < 0 ? "−" : "", u = ["B", "KB", "MB", "GB", "TB"], v = Math.abs(b), i = 0;
    while (v >= 1024 && i < u.length - 1) { v /= 1024; i++; }
    return signo + (i === 0 || v >= 100 ? String(Math.round(v)) : v.toFixed(1).replace(".", ",")) + " " + u[i];
}
