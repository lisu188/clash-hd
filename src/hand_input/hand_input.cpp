// Test-only DirectInput for hidden-desktop runs of the game. It owns no device.
//
// It follows the rules Windows documents for a foreground device: Acquire works
// only while the game's window is the active one; losing that position takes the
// device away; a lost device reports INPUTLOST until the next Acquire attempt and
// NOTACQUIRED after a refused one. Failed reads leave the caller's buffer alone.
// Activation messages that reach the game's thread are logged with their time.
#define WIN32_LEAN_AND_MEAN
#define DIRECTINPUT_VERSION 0x0300
#include <windows.h>
#include <dinput.h>
#include <share.h>
#include <stdarg.h>
#include <stdio.h>

struct Control {
    volatile LONG move_x, move_y, buttons, key;  // host: total movement asked for, held buttons, held scan code
    volatile LONG refuse;                        // host: refuse this many further Acquire calls
    volatile LONG away;                          // host: another program is in front
    volatile LONG acquire_ok[2], acquire_refused[2], read_ok[2], read_failed[2], acquired[2], lost[2], last_read[2];
};

static Control* g_control;
static FILE* g_log;
static DWORD g_start;
static HWND g_window;
static HHOOK g_hook;
static const char* const kNames[2] = {"mouse", "keyboard"};
static HRESULT g_unread[2] = {DIERR_NOTACQUIRED, DIERR_NOTACQUIRED};
static LONG g_seen_x, g_seen_y;

static void note(const char* format, ...) {
    if (!g_log) return;
    fprintf(g_log, "%7.3f ", (GetTickCount() - g_start) / 1000.0);
    va_list args;
    va_start(args, format);
    vfprintf(g_log, format, args);
    va_end(args);
    fputc('\n', g_log);
    fflush(g_log);
}

static const char* window_name(HWND window, char (&text)[80]) {
    char name[48] = "";
    if (window) GetClassNameA(window, name, sizeof(name));
    sprintf_s(text, "%p %s%s", window, name, window && window == g_window ? " (game window)" : "");
    return text;
}

static BOOL CALLBACK dialog_text(HWND child, LPARAM) {
    char name[48] = "", text[600] = "";
    GetClassNameA(child, name, sizeof(name));
    GetWindowTextA(child, text, sizeof(text));
    for (char* p = text; *p; ++p) if (*p == '\r' || *p == '\n') *p = ' ';
    if (text[0]) note("    %s: \"%s\"", name, text);
    return TRUE;
}

static void lose(const char* why) {
    for (int i = 0; i < 2; ++i) {
        if (!g_control->acquired[i]) continue;
        InterlockedExchange(&g_control->acquired[i], 0);
        InterlockedIncrement(&g_control->lost[i]);
        g_unread[i] = DIERR_INPUTLOST;
        note("%s LOST: %s", kNames[i], why);
    }
}

static LRESULT CALLBACK messages(int code, WPARAM wparam, LPARAM lparam) {
    if (code == HC_ACTION) {
        const CWPSTRUCT* m = reinterpret_cast<const CWPSTRUCT*>(lparam);
        char target[80], other[80];
        switch (m->message) {
        case WM_ACTIVATEAPP:
            note("message ACTIVATEAPP=%u to %s", (unsigned)m->wParam, window_name(m->hwnd, target));
            break;
        case WM_ACTIVATE:
            note("message ACTIVATE=%u to %s, other %s", LOWORD(m->wParam), window_name(m->hwnd, target),
                 window_name(reinterpret_cast<HWND>(m->lParam), other));
            if (m->hwnd == g_window && LOWORD(m->wParam) == WA_INACTIVE) lose("the game window was deactivated");
            if (m->hwnd != g_window && LOWORD(m->wParam) != WA_INACTIVE) {
                dialog_text(m->hwnd, 0);
                EnumChildWindows(m->hwnd, dialog_text, 0);
            }
            break;
        case WM_SETFOCUS:
        case WM_KILLFOCUS:
            note("message %s to %s", m->message == WM_SETFOCUS ? "SETFOCUS" : "KILLFOCUS", window_name(m->hwnd, target));
            break;
        case WM_DISPLAYCHANGE:
            note("message DISPLAYCHANGE %ux%u", LOWORD(m->lParam), HIWORD(m->lParam));
            break;
        case WM_SIZE:
            note("message SIZE %ux%u to %s", LOWORD(m->lParam), HIWORD(m->lParam), window_name(m->hwnd, target));
            break;
        case WM_DESTROY:
            note("message DESTROY to %s", window_name(m->hwnd, target));
            break;
        }
    }
    return CallNextHookEx(g_hook, code, wparam, lparam);
}

// The first fatal exceptions, with the return addresses left on the stack.
static LONG CALLBACK crash(EXCEPTION_POINTERS* info) {
    static LONG rows = 0;
    const DWORD code = info->ExceptionRecord->ExceptionCode;
    if (code != EXCEPTION_ACCESS_VIOLATION && code != EXCEPTION_STACK_OVERFLOW && code != EXCEPTION_INT_DIVIDE_BY_ZERO &&
        code != EXCEPTION_ILLEGAL_INSTRUCTION && code != EXCEPTION_PRIV_INSTRUCTION && code != 0xC0000374 && code != 0xC0000409)
        return EXCEPTION_CONTINUE_SEARCH;
    if (InterlockedIncrement(&rows) > 3) return EXCEPTION_CONTINUE_SEARCH;
    const CONTEXT* c = info->ContextRecord;
    const NT_TIB* tib = reinterpret_cast<const NT_TIB*>(NtCurrentTeb());
    note("EXCEPTION %08lx at %p thread %lu: eax=%08lx ebx=%08lx ecx=%08lx edx=%08lx esi=%08lx edi=%08lx ebp=%08lx esp=%08lx; stack %p..%p",
         code, info->ExceptionRecord->ExceptionAddress, GetCurrentThreadId(), c->Eax, c->Ebx, c->Ecx, c->Edx, c->Esi, c->Edi, c->Ebp,
         c->Esp, tib->StackLimit, tib->StackBase);
    if (code == EXCEPTION_ACCESS_VIOLATION)
        note("    %s address %08lx", info->ExceptionRecord->ExceptionInformation[0] ? "writing" : "reading",
             static_cast<DWORD>(info->ExceptionRecord->ExceptionInformation[1]));
    int shown = 0;
    for (const DWORD* at = reinterpret_cast<const DWORD*>(c->Esp & ~3u); at < tib->StackBase && shown < 60; ++at) {
        const DWORD value = *at;
        const bool code_address = (value >= 0x401000 && value < 0x4EA000) || (value >= 0x550000 && value < 0x650000);
        if (!code_address) continue;
        const BYTE* before = reinterpret_cast<const BYTE*>(value - 5);
        if (before[0] != 0xE8 && before[3] != 0xFF && before[2] != 0xFF && before[-1] != 0xFF) continue;  // not after a call
        note("    esp+%05lx return %08lx", static_cast<DWORD>(reinterpret_cast<DWORD_PTR>(at) - c->Esp), value);
        ++shown;
    }
    return EXCEPTION_CONTINUE_SEARCH;
}

class Device : public IDirectInputDeviceA {
public:
    explicit Device(int kind) : references(1), kind(kind), flags(0) {}
    STDMETHODIMP QueryInterface(REFIID, void** out) { *out = NULL; return E_NOINTERFACE; }
    STDMETHODIMP_(ULONG) AddRef() { return InterlockedIncrement(&references); }
    STDMETHODIMP_(ULONG) Release() { return InterlockedDecrement(&references); }
    STDMETHODIMP GetCapabilities(LPDIDEVCAPS) { return DIERR_UNSUPPORTED; }
    STDMETHODIMP EnumObjects(LPDIENUMDEVICEOBJECTSCALLBACKA, LPVOID, DWORD) { return DIERR_UNSUPPORTED; }
    STDMETHODIMP GetProperty(REFGUID, LPDIPROPHEADER) { return DIERR_UNSUPPORTED; }
    STDMETHODIMP SetProperty(REFGUID, LPCDIPROPHEADER) { return DI_OK; }
    STDMETHODIMP Acquire() {
        if (g_control->acquired[kind]) return S_FALSE;
        const HWND active = GetActiveWindow();
        const bool asked = g_control->refuse > 0;
        if (asked) InterlockedDecrement(&g_control->refuse);
        if (asked || g_control->away || active != g_window) {
            char text[80];
            g_unread[kind] = DIERR_NOTACQUIRED;
            if (InterlockedIncrement(&g_control->acquire_refused[kind]) <= 5)
                note("%s Acquire REFUSED (asked %d, away %ld, active window %s)", kNames[kind], asked, g_control->away,
                     window_name(active, text));
            return E_ACCESSDENIED;
        }
        if (kind == 0) { g_seen_x = g_control->move_x; g_seen_y = g_control->move_y; }
        InterlockedExchange(&g_control->acquired[kind], 1);
        InterlockedIncrement(&g_control->acquire_ok[kind]);
        note("%s Acquire ok", kNames[kind]);
        return DI_OK;
    }
    STDMETHODIMP Unacquire() {
        const LONG had = InterlockedExchange(&g_control->acquired[kind], 0);
        g_unread[kind] = DIERR_NOTACQUIRED;
        note("%s Unacquire by the game (had it: %ld)", kNames[kind], had);
        return had ? DI_OK : DI_NOEFFECT;
    }
    STDMETHODIMP GetDeviceState(DWORD size, LPVOID data) {
        if (g_control->away) lose("another program came in front");
        if (!g_control->acquired[kind]) {
            InterlockedIncrement(&g_control->read_failed[kind]);
            InterlockedExchange(&g_control->last_read[kind], g_unread[kind]);
            return g_unread[kind];
        }
        ZeroMemory(data, size);
        if (kind == 0 && size >= sizeof(DIMOUSESTATE)) {
            DIMOUSESTATE* state = static_cast<DIMOUSESTATE*>(data);
            const LONG x = g_control->move_x, y = g_control->move_y;
            state->lX = x - g_seen_x;
            state->lY = y - g_seen_y;
            g_seen_x = x;
            g_seen_y = y;
            for (int i = 0; i < 2; ++i) state->rgbButtons[i] = (g_control->buttons >> i) & 1 ? 0x80 : 0;
        } else if (kind == 1 && size == 256 && g_control->key > 0 && g_control->key < 256) {
            static_cast<BYTE*>(data)[g_control->key] = 0x80;
        }
        InterlockedIncrement(&g_control->read_ok[kind]);
        InterlockedExchange(&g_control->last_read[kind], DI_OK);
        return DI_OK;
    }
    STDMETHODIMP GetDeviceData(DWORD, LPDIDEVICEOBJECTDATA, LPDWORD, DWORD) { return DIERR_UNSUPPORTED; }
    STDMETHODIMP SetDataFormat(LPCDIDATAFORMAT format) {
        note("%s SetDataFormat bytes=%lu flags=%#lx", kNames[kind], format->dwDataSize, format->dwFlags);
        return DI_OK;
    }
    STDMETHODIMP SetEventNotification(HANDLE) { return DI_OK; }
    STDMETHODIMP SetCooperativeLevel(HWND window, DWORD level) {
        char text[80];
        flags = level;
        if (!g_window) {
            g_window = window;
            g_hook = SetWindowsHookExA(WH_CALLWNDPROC, messages, NULL, GetWindowThreadProcessId(window, NULL));
        }
        note("%s SetCooperativeLevel %#lx on %s; same thread: %d", kNames[kind], level, window_name(window, text),
             GetWindowThreadProcessId(window, NULL) == GetCurrentThreadId());
        return DI_OK;
    }
    STDMETHODIMP GetObjectInfo(LPDIDEVICEOBJECTINSTANCEA, DWORD, DWORD) { return DIERR_UNSUPPORTED; }
    STDMETHODIMP GetDeviceInfo(LPDIDEVICEINSTANCEA) { return DIERR_UNSUPPORTED; }
    STDMETHODIMP RunControlPanel(HWND, DWORD) { return DI_OK; }
    STDMETHODIMP Initialize(HINSTANCE, DWORD, REFGUID) { return DI_OK; }
private:
    LONG references;
    int kind;
    DWORD flags;
};

class Input : public IDirectInputA {
public:
    Input() : references(1) {}
    STDMETHODIMP QueryInterface(REFIID, void** out) { *out = NULL; return E_NOINTERFACE; }
    STDMETHODIMP_(ULONG) AddRef() { return InterlockedIncrement(&references); }
    STDMETHODIMP_(ULONG) Release() { return InterlockedDecrement(&references); }
    STDMETHODIMP CreateDevice(REFGUID guid, LPDIRECTINPUTDEVICEA* out, LPUNKNOWN) {
        static const GUID mouse = {0x6F1D2B60, 0xD5A0, 0x11CF, {0xBF, 0xC7, 0x44, 0x45, 0x53, 0x54, 0x00, 0x00}};
        static const GUID keyboard = {0x6F1D2B61, 0xD5A0, 0x11CF, {0xBF, 0xC7, 0x44, 0x45, 0x53, 0x54, 0x00, 0x00}};
        const int kind = guid == mouse ? 0 : guid == keyboard ? 1 : -1;
        if (kind < 0) { *out = NULL; return DIERR_DEVICENOTREG; }
        *out = new Device(kind);
        note("%s created", kNames[kind]);
        return DI_OK;
    }
    STDMETHODIMP EnumDevices(DWORD, LPDIENUMDEVICESCALLBACKA, LPVOID, DWORD) { return DI_OK; }
    STDMETHODIMP GetDeviceStatus(REFGUID) { return DI_OK; }
    STDMETHODIMP RunControlPanel(HWND, DWORD) { return DI_OK; }
    STDMETHODIMP Initialize(HINSTANCE, DWORD) { return DI_OK; }
private:
    LONG references;
};

extern "C" HRESULT WINAPI DirectInputCreateA(HINSTANCE, DWORD version, LPDIRECTINPUTA* out, LPUNKNOWN) {
    char path[MAX_PATH] = "", name[128] = "";
    g_start = GetTickCount();
    GetEnvironmentVariableA("CLASH_TEST_INPUT_LOG", path, sizeof(path));
    GetEnvironmentVariableA("CLASH_TEST_INPUT_MAP", name, sizeof(name));
    if (path[0]) g_log = _fsopen(path, "w", _SH_DENYNO);
    HANDLE mapping = name[0] ? OpenFileMappingA(FILE_MAP_ALL_ACCESS, FALSE, name) : NULL;
    g_control = mapping ? static_cast<Control*>(MapViewOfFile(mapping, FILE_MAP_ALL_ACCESS, 0, 0, sizeof(Control))) : NULL;
    if (!g_control) return DIERR_GENERIC;  // only a test host may use this library
    note("DirectInputCreateA version %#lx", version);
    ULONG guarantee = 0x10000;
    SetThreadStackGuarantee(&guarantee);
    AddVectoredExceptionHandler(1, crash);
    *out = new Input();
    return DI_OK;
}
