/*
 * lanzador.c — Chimera.exe, ChimeraCode.exe… y sus alias (ch.exe, ch-code.exe…).
 *
 * No lleva Chimera dentro: arranca el Python oficial de `runtime\` (firmado por la
 * Python Software Foundation) con `-m chimera_arranque <este .exe> <argumentos>` y
 * espera a que acabe. Con PyInstaller cada versión era un .exe nuevo y sin firmar, y
 * Defender lo ponía en cuarentena («Trojan:Win32/Bearfoos.A!ml»). Éste se compila UNA
 * vez (`compilar.py`) y se versiona en `bin/`: sus bytes no cambian entre versiones.
 *
 * Espera al hijo para que el Administrador de tareas lo agrupe bajo el icono de Chimera
 * y para devolver su código de salida. Un Job lo cierra si muere el lanzador.
 */
#define WIN32_LEAN_AND_MEAN
#define UNICODE
#define _UNICODE
#include <windows.h>
#include <wchar.h>

#define LARGO 32768

static void avisar(const wchar_t *texto)
{
    MessageBoxW(NULL, texto, L"Chimera", MB_OK | MB_ICONERROR);
}

/* Lo que va detrás del nombre del programa en la línea de órdenes, tal cual. */
static const wchar_t *argumentos(const wchar_t *linea)
{
    if (*linea == L'"') {
        linea++;
        while (*linea && *linea != L'"')
            linea++;
        if (*linea == L'"')
            linea++;
    } else {
        while (*linea && *linea != L' ' && *linea != L'\t')
            linea++;
    }
    while (*linea == L' ' || *linea == L'\t')
        linea++;
    return linea;
}

int WINAPI wWinMain(HINSTANCE inst, HINSTANCE previa, PWSTR linea_ansi, int mostrar)
{
    static wchar_t propio[MAX_PATH * 4], python[MAX_PATH * 4], orden[LARGO];
    wchar_t *barra;
    STARTUPINFOW si;
    PROCESS_INFORMATION pi;
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION limite;
    HANDLE job;
    DWORD codigo = 1, n;
    (void)inst; (void)previa; (void)linea_ansi; (void)mostrar;

    n = GetModuleFileNameW(NULL, propio, MAX_PATH * 4);
    if (n == 0 || n >= MAX_PATH * 4)
        return 1;
    wcscpy_s(python, MAX_PATH * 4, propio);
    barra = wcsrchr(python, L'\\');
    if (barra == NULL)
        return 1;
    barra[1] = L'\0';
    wcscat_s(python, MAX_PATH * 4, L"runtime\\pythonw.exe");
    if (GetFileAttributesW(python) == INVALID_FILE_ATTRIBUTES) {
        avisar(L"Falta la carpeta runtime de Chimera. Vuelve a instalar Chimera.");
        return 1;
    }

    if (swprintf(orden, LARGO, L"\"%s\" -m chimera_arranque \"%s\" %s",
                 python, propio, argumentos(GetCommandLineW())) < 0) {
        avisar(L"La orden es demasiado larga.");
        return 1;
    }

    /* Lanzado desde una terminal: la comparte con el hijo (chimera.py la hereda
     * con AttachConsole, como hacía el .exe de antes). */
    AttachConsole(ATTACH_PARENT_PROCESS);

    /* Lo que trae del acceso directo o de quien lo lanzó (ventana oculta, salida
     * redirigida, nombre del acceso) pasa igual al hijo. */
    GetStartupInfoW(&si);
    si.cb = sizeof si;
    si.lpReserved = NULL;
    si.cbReserved2 = 0;
    si.lpReserved2 = NULL;

    /* Sólo el Python va en el Job: lo que él abra (terminales, navegador) sale fuera
     * y no se cierra con él. */
    job = CreateJobObjectW(NULL, NULL);
    if (job != NULL) {
        ZeroMemory(&limite, sizeof limite);
        limite.BasicLimitInformation.LimitFlags =
            JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE | JOB_OBJECT_LIMIT_SILENT_BREAKAWAY_OK;
        SetInformationJobObject(job, JobObjectExtendedLimitInformation, &limite, sizeof limite);
    }

    if (!CreateProcessW(python, orden, NULL, NULL, TRUE, CREATE_SUSPENDED, NULL, NULL, &si, &pi)) {
        avisar(L"No se pudo arrancar Chimera.");
        return 1;
    }
    if (job != NULL)
        AssignProcessToJobObject(job, pi.hProcess);
    ResumeThread(pi.hThread);
    CloseHandle(pi.hThread);

    WaitForSingleObject(pi.hProcess, INFINITE);
    GetExitCodeProcess(pi.hProcess, &codigo);
    CloseHandle(pi.hProcess);
    return (int)codigo;
}
