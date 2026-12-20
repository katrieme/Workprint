"""Appels Win32 via ctypes (aucune dépendance externe).

Fenêtre au premier plan, processus, inactivité, verrouillage, presse-papiers, icônes.
Le texte du presse-papiers n'est lu qu'au niveau Complet (voir collectors.py).
"""

from __future__ import annotations

import ctypes
import os
import sys
from ctypes import wintypes
from functools import lru_cache

IS_WINDOWS = sys.platform == "win32"

if IS_WINDOWS:
    user32 = ctypes.WinDLL("user32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    version = ctypes.WinDLL("version", use_last_error=True)

    class LASTINPUTINFO(ctypes.Structure):
        _fields_ = [("cbSize", wintypes.UINT), ("dwTime", wintypes.DWORD)]

    user32.GetForegroundWindow.restype = wintypes.HWND
    user32.GetWindowTextLengthW.argtypes = [wintypes.HWND]
    user32.GetWindowTextW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.GetWindowThreadProcessId.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.DWORD)]
    user32.GetClipboardSequenceNumber.restype = wintypes.DWORD
    user32.OpenInputDesktop.restype = wintypes.HANDLE
    user32.OpenInputDesktop.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    user32.SwitchDesktop.argtypes = [wintypes.HANDLE]
    user32.CloseDesktop.argtypes = [wintypes.HANDLE]
    user32.MessageBoxW.argtypes = [wintypes.HWND, wintypes.LPCWSTR, wintypes.LPCWSTR, wintypes.UINT]
    kernel32.GetTickCount64.restype = ctypes.c_ulonglong
    kernel32.OpenProcess.restype = wintypes.HANDLE
    kernel32.OpenProcess.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.DWORD]
    kernel32.QueryFullProcessImageNameW.argtypes = [
        wintypes.HANDLE,
        wintypes.DWORD,
        wintypes.LPWSTR,
        ctypes.POINTER(wintypes.DWORD),
    ]
    kernel32.CloseHandle.argtypes = [wintypes.HANDLE]
    kernel32.CreateMutexW.restype = wintypes.HANDLE
    kernel32.CreateMutexW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.LPCWSTR]

    gdi32 = ctypes.WinDLL("gdi32", use_last_error=True)
    user32.GetClipboardData.restype = wintypes.HANDLE
    user32.GetClipboardData.argtypes = [wintypes.UINT]
    user32.IsClipboardFormatAvailable.argtypes = [wintypes.UINT]
    user32.RegisterClipboardFormatW.restype = wintypes.UINT
    user32.RegisterClipboardFormatW.argtypes = [wintypes.LPCWSTR]
    user32.OpenClipboard.argtypes = [wintypes.HWND]
    user32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    user32.PrivateExtractIconsW.argtypes = [
        wintypes.LPCWSTR, ctypes.c_int, ctypes.c_int, ctypes.c_int,
        ctypes.POINTER(wintypes.HICON), ctypes.c_void_p, wintypes.UINT, wintypes.UINT,
    ]  # fmt: skip
    user32.DrawIconEx.argtypes = [
        wintypes.HDC, ctypes.c_int, ctypes.c_int, wintypes.HICON, ctypes.c_int, ctypes.c_int,
        wintypes.UINT, wintypes.HBRUSH, wintypes.UINT,
    ]  # fmt: skip
    user32.DestroyIcon.argtypes = [wintypes.HICON]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [wintypes.HANDLE]
    kernel32.GlobalUnlock.argtypes = [wintypes.HANDLE]
    gdi32.CreateCompatibleDC.restype = wintypes.HDC
    gdi32.CreateCompatibleDC.argtypes = [wintypes.HDC]
    gdi32.CreateDIBSection.restype = wintypes.HBITMAP
    gdi32.CreateDIBSection.argtypes = [
        wintypes.HDC, ctypes.c_void_p, wintypes.UINT, ctypes.POINTER(ctypes.c_void_p), wintypes.HANDLE, wintypes.DWORD,
    ]  # fmt: skip
    gdi32.SelectObject.restype = wintypes.HGDIOBJ
    gdi32.SelectObject.argtypes = [wintypes.HDC, wintypes.HGDIOBJ]
    gdi32.DeleteObject.argtypes = [wintypes.HGDIOBJ]
    gdi32.DeleteDC.argtypes = [wintypes.HDC]
    user32.GetClipboardOwner.restype = wintypes.HWND
    user32.GetClassNameW.argtypes = [wintypes.HWND, wintypes.LPWSTR, ctypes.c_int]
    user32.IsWindowVisible.argtypes = [wintypes.HWND]
    user32.GetWindowDC.restype = wintypes.HDC
    user32.GetWindowDC.argtypes = [wintypes.HWND]
    user32.ReleaseDC.argtypes = [wintypes.HWND, wintypes.HDC]
    user32.PrintWindow.argtypes = [wintypes.HWND, wintypes.HDC, wintypes.UINT]
    WNDENUMPROC = ctypes.WINFUNCTYPE(wintypes.BOOL, wintypes.HWND, wintypes.LPARAM)
    user32.EnumWindows.argtypes = [WNDENUMPROC, wintypes.LPARAM]
    kernel32.CreateEventW.restype = wintypes.HANDLE
    kernel32.CreateEventW.argtypes = [wintypes.LPVOID, wintypes.BOOL, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.OpenEventW.restype = wintypes.HANDLE
    kernel32.OpenEventW.argtypes = [wintypes.DWORD, wintypes.BOOL, wintypes.LPCWSTR]
    kernel32.SetEvent.argtypes = [wintypes.HANDLE]
    kernel32.WaitForSingleObject.restype = wintypes.DWORD
    kernel32.WaitForSingleObject.argtypes = [wintypes.HANDLE, wintypes.DWORD]
    kernel32.WaitForMultipleObjects.restype = wintypes.DWORD
    kernel32.WaitForMultipleObjects.argtypes = [
        wintypes.DWORD,
        ctypes.POINTER(wintypes.HANDLE),
        wintypes.BOOL,
        wintypes.DWORD,
    ]
    kernel32.GlobalSize.restype = ctypes.c_size_t
    kernel32.GlobalSize.argtypes = [wintypes.HANDLE]
    user32.GetAncestor.restype = wintypes.HWND
    user32.GetAncestor.argtypes = [wintypes.HWND, wintypes.UINT]
    user32.WindowFromPoint.restype = wintypes.HWND
    user32.WindowFromPoint.argtypes = [wintypes.POINT]
    user32.GetSystemMetrics.argtypes = [ctypes.c_int]
    user32.GetCursorPos.argtypes = [ctypes.POINTER(wintypes.POINT)]

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
CF_UNICODETEXT = 13
ERROR_ALREADY_EXISTS = 183
MB_OK, MB_ICONERROR, MB_ICONWARN, MB_ICONINFO, MB_TOPMOST = 0x0, 0x10, 0x30, 0x40, 0x40000
GA_ROOT = 2
SM_SWAPBUTTON = 23


def window_pid(hwnd) -> int:
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    return int(pid.value)


def window_title(hwnd) -> str:
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return buf.value


def window_class(hwnd) -> str:
    buf = ctypes.create_unicode_buffer(256)
    user32.GetClassNameW(hwnd, buf, 256)
    return buf.value


def root_window(hwnd) -> int:
    """Fenêtre principale (racine) qui contient `hwnd`, 0 si inconnue."""
    if not hwnd:
        return 0
    return int(user32.GetAncestor(hwnd, GA_ROOT) or 0)


def window_at(x: int, y: int) -> int:
    """Fenêtre principale sous le point (x, y) de l'écran, 0 si aucune."""
    hwnd = user32.WindowFromPoint(wintypes.POINT(int(x), int(y)))
    return root_window(hwnd) if hwnd else 0


def is_window_visible(hwnd) -> bool:
    return bool(hwnd and user32.IsWindowVisible(hwnd))


def cursor_pos() -> tuple[int, int] | None:
    pt = wintypes.POINT()
    if not user32.GetCursorPos(ctypes.byref(pt)):
        return None
    return int(pt.x), int(pt.y)


def mouse_buttons_swapped() -> bool:
    """Vrai si les boutons de la souris sont inversés (gauchers) : le clic principal est alors le droit."""
    return bool(user32.GetSystemMetrics(SM_SWAPBUTTON))


def foreground_window() -> tuple[int, int, str]:
    """Retourne (hwnd, pid, titre) de la fenêtre active."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0, 0, ""
    return int(hwnd), window_pid(hwnd), window_title(hwnd)


def top_windows() -> list[tuple[int, int, str]]:
    """(hwnd, pid, titre) des fenêtres principales visibles et titrées."""
    found: list[tuple[int, int, str]] = []

    def visit(hwnd, _):
        if user32.IsWindowVisible(hwnd) and user32.GetWindowTextLengthW(hwnd):
            found.append((int(hwnd), window_pid(hwnd), window_title(hwnd)))
        return True

    user32.EnumWindows(WNDENUMPROC(visit), 0)
    return found


def process_name(pid: int) -> str:
    """Nom de l'exécutable en minuscules (ex. 'excel.exe'), « inconnu » si illisible."""
    return os.path.basename(process_path(pid)).lower() or "inconnu"


def process_path(pid: int) -> str:
    if not pid:
        return ""
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return ""
    try:
        size = wintypes.DWORD(1024)
        buf = ctypes.create_unicode_buffer(size.value)
        if kernel32.QueryFullProcessImageNameW(handle, 0, buf, ctypes.byref(size)):
            return buf.value
        return ""
    finally:
        kernel32.CloseHandle(handle)


@lru_cache(maxsize=512)
def file_description(path: str) -> str:
    """Nom lisible de l'exécutable (ex. 'Microsoft Excel'), lu dans ses ressources."""
    if not path or not os.path.exists(path):
        return ""
    try:
        size = version.GetFileVersionInfoSizeW(path, None)
        if not size:
            return ""
        data = ctypes.create_string_buffer(size)
        if not version.GetFileVersionInfoW(path, 0, size, data):
            return ""
        ptr = ctypes.c_void_p()
        length = wintypes.UINT()
        if (
            not version.VerQueryValueW(data, "\\VarFileInfo\\Translation", ctypes.byref(ptr), ctypes.byref(length))
            or not length.value
        ):
            return ""
        lang, codepage = ctypes.cast(ptr, ctypes.POINTER(wintypes.WORD * 2)).contents
        for key in ("FileDescription", "ProductName"):
            sub = f"\\StringFileInfo\\{lang:04x}{codepage:04x}\\{key}"
            if version.VerQueryValueW(data, sub, ctypes.byref(ptr), ctypes.byref(length)) and length.value:
                value = ctypes.wstring_at(ptr, length.value - 1).strip()
                if value:
                    return value[:120]
    except OSError:
        pass
    return ""


def idle_seconds() -> float:
    info = LASTINPUTINFO()
    info.cbSize = ctypes.sizeof(LASTINPUTINFO)
    if not user32.GetLastInputInfo(ctypes.byref(info)):
        return 0.0
    now = kernel32.GetTickCount64() & 0xFFFFFFFF
    return ((now - info.dwTime) & 0xFFFFFFFF) / 1000.0


def clipboard_sequence() -> int:
    """Compteur incrémenté à chaque copie."""
    return int(user32.GetClipboardSequenceNumber())


PRIVATE_CLIPBOARD_FORMATS = (
    "ExcludeClipboardContentFromMonitorProcessing",
    "CanIncludeInClipboardHistory",
    "CanUploadToCloudClipboard",
    "Clipboard Viewer Ignore",
)


def clipboard_private() -> bool:
    """Vrai si le logiciel qui a copié a marqué la copie comme privée.

    Les gestionnaires de mots de passe posent ExcludeClipboardContentFromMonitorProcessing,
    CanIncludeInClipboardHistory ou Clipboard Viewer Ignore : ces copies ne sont pas notées.
    """
    for name in PRIVATE_CLIPBOARD_FORMATS:
        fmt = user32.RegisterClipboardFormatW(name)
        if fmt and user32.IsClipboardFormatAvailable(fmt):
            return True
    return False


def clipboard_owner() -> tuple[int, int]:
    """(hwnd, pid) de la fenêtre propriétaire du presse-papiers, (0, 0) si inconnue."""
    hwnd = user32.GetClipboardOwner()
    if not hwnd:
        return 0, 0
    return int(hwnd), window_pid(hwnd)


def clipboard_text(limit: int = 2000) -> str:
    """Texte copié (niveau Complet seulement). Rien n'est lu pour une copie marquée privée."""
    if clipboard_private():
        return ""
    if not user32.IsClipboardFormatAvailable(CF_UNICODETEXT):
        return ""
    for _ in range(5):
        if user32.OpenClipboard(None):
            break
        kernel32.Sleep(30)
    else:
        return ""
    try:
        handle = user32.GetClipboardData(CF_UNICODETEXT)
        if not handle:
            return ""
        size = kernel32.GlobalSize(handle)  # taille réelle du bloc : on ne lit jamais au-delà
        ptr = kernel32.GlobalLock(handle)
        if not ptr:
            return ""
        try:
            count = min(size // 2, limit)
            return ctypes.wstring_at(ptr, count).split("\0", 1)[0] if count else ""
        finally:
            kernel32.GlobalUnlock(handle)
    finally:
        user32.CloseClipboard()


def window_rect(hwnd: int) -> tuple[int, int, int, int] | None:
    rect = wintypes.RECT()
    if not hwnd or not user32.GetWindowRect(hwnd, ctypes.byref(rect)):
        return None
    if rect.right - rect.left < 50 or rect.bottom - rect.top < 50:
        return None
    return rect.left, rect.top, rect.right, rect.bottom


def capture_window(hwnd: int):
    """Image (PIL) de la fenêtre seule, dessinée par elle-même : les autres fenêtres posées
    par-dessus (fenêtre privée, logiciel exclu) n'apparaissent jamais. None si impossible."""
    rect = window_rect(hwnd)
    if not rect:
        return None
    width, height = rect[2] - rect[0], rect[3] - rect[1]
    hdc_win = user32.GetWindowDC(hwnd)
    if not hdc_win:
        return None
    hdc = gdi32.CreateCompatibleDC(hdc_win)
    bits = ctypes.c_void_p()
    bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), width, -height, 1, 32, 0, 0, 0, 0, 0, 0)
    hbmp = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    try:
        if not hbmp or not bits:
            return None
        old = gdi32.SelectObject(hdc, hbmp)
        ok = user32.PrintWindow(hwnd, hdc, 2)  # PW_RENDERFULLCONTENT
        raw = ctypes.string_at(bits, width * height * 4)
        gdi32.SelectObject(hdc, old)
        if not ok:
            return None
        from PIL import Image

        return Image.frombuffer("RGBA", (width, height), raw, "raw", "BGRA", 0, 1).convert("RGB")
    except Exception:
        return None
    finally:
        if hbmp:
            gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc)
        user32.ReleaseDC(hwnd, hdc_win)


class BITMAPINFOHEADER(ctypes.Structure):
    _fields_ = [
        ("biSize", wintypes.DWORD), ("biWidth", wintypes.LONG), ("biHeight", wintypes.LONG),
        ("biPlanes", wintypes.WORD), ("biBitCount", wintypes.WORD), ("biCompression", wintypes.DWORD),
        ("biSizeImage", wintypes.DWORD), ("biXPelsPerMeter", wintypes.LONG), ("biYPelsPerMeter", wintypes.LONG),
        ("biClrUsed", wintypes.DWORD), ("biClrImportant", wintypes.DWORD),
    ]  # fmt: skip


def exe_icon_png(path: str, size: int = 48) -> bytes | None:
    """Icône de l'exécutable en PNG (pour le tableau de bord)."""
    if not path or not os.path.exists(path):
        return None
    hicon = wintypes.HICON()
    if user32.PrivateExtractIconsW(path, 0, size, size, ctypes.byref(hicon), None, 1, 0) != 1 or not hicon:
        return None
    hdc = gdi32.CreateCompatibleDC(None)
    bits = ctypes.c_void_p()
    bmi = BITMAPINFOHEADER(ctypes.sizeof(BITMAPINFOHEADER), size, -size, 1, 32, 0, 0, 0, 0, 0, 0)
    hbmp = gdi32.CreateDIBSection(hdc, ctypes.byref(bmi), 0, ctypes.byref(bits), None, 0)
    try:
        if not hbmp or not bits:
            return None
        old = gdi32.SelectObject(hdc, hbmp)
        user32.DrawIconEx(hdc, 0, 0, hicon, size, size, 0, None, 3)  # DI_NORMAL
        raw = ctypes.string_at(bits, size * size * 4)
        gdi32.SelectObject(hdc, old)
        from io import BytesIO

        from PIL import Image

        img = Image.frombuffer("RGBA", (size, size), raw, "raw", "BGRA", 0, 1)
        if not any(img.getchannel("A").getdata()):  # ancienne icône sans transparence
            img.putalpha(255)
        out = BytesIO()
        img.save(out, "PNG")
        return out.getvalue()
    except Exception:
        return None
    finally:
        if hbmp:
            gdi32.DeleteObject(hbmp)
        gdi32.DeleteDC(hdc)
        user32.DestroyIcon(hicon)


def dpi_aware() -> None:
    """Coordonnées en vrais pixels (captures et clics justes sur les écrans mis à l'échelle)."""
    try:
        ctypes.WinDLL("shcore").SetProcessDpiAwareness(2)
    except (OSError, AttributeError):
        pass


def session_locked() -> bool:
    """Vrai si le bureau interactif n'est pas accessible (écran verrouillé, UAC)."""
    DESKTOP_SWITCHDESKTOP = 0x0100
    hdesk = user32.OpenInputDesktop(0, False, DESKTOP_SWITCHDESKTOP)
    if not hdesk:
        return True
    try:
        return not user32.SwitchDesktop(hdesk)
    finally:
        user32.CloseDesktop(hdesk)


def single_instance(name: str):
    """Mutex nommé : renvoie le handle, ou None si une instance tourne déjà."""
    handle = kernel32.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        return None
    return handle


def message_box(text: str, title: str = "Workprint", flags: int = MB_OK | MB_ICONINFO) -> int:
    return user32.MessageBoxW(None, text, title, flags | MB_TOPMOST)


def named_event(name: str):
    """Événement nommé (session courante) : `--quitter` arrête l'instance, un second lancement
    lui demande d'ouvrir le tableau de bord."""
    return kernel32.CreateEventW(None, False, False, name) or None


def wait_event(handle, timeout_ms: int) -> bool:
    return kernel32.WaitForSingleObject(handle, timeout_ms) == 0  # WAIT_OBJECT_0


def wait_any(handles: list, timeout_ms: int) -> int:
    """Index de l'événement déclenché parmi `handles`, -1 à l'expiration du délai."""
    if not handles:
        kernel32.Sleep(timeout_ms)
        return -1
    array = (wintypes.HANDLE * len(handles))(*handles)
    result = kernel32.WaitForMultipleObjects(len(handles), array, False, timeout_ms)
    return int(result) if result < len(handles) else -1


def signal_event(name: str) -> bool:
    """Déclenche l'événement nommé s'il existe (une instance tourne). Vrai si c'est le cas."""
    handle = kernel32.OpenEventW(0x0002, False, name)  # EVENT_MODIFY_STATE
    if not handle:
        return False
    try:
        return bool(kernel32.SetEvent(handle))
    finally:
        kernel32.CloseHandle(handle)
