"""Appels Win32 via ctypes (aucune dépendance externe).

Seules des métadonnées sont lues : fenêtre au premier plan, processus,
inactivité, compteur du presse-papiers (jamais son contenu), verrouillage.
Aucun hook clavier/souris n'est installé.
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
    secur32 = ctypes.WinDLL("secur32", use_last_error=True)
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

PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
ERROR_ALREADY_EXISTS = 183
MB_OK, MB_YESNO, MB_ICONINFO, MB_ICONWARN, MB_TOPMOST = 0x0, 0x4, 0x40, 0x30, 0x40000
IDYES = 6


def foreground_window() -> tuple[int, int, str]:
    """Retourne (hwnd, pid, titre) de la fenêtre active."""
    hwnd = user32.GetForegroundWindow()
    if not hwnd:
        return 0, 0, ""
    pid = wintypes.DWORD()
    user32.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
    length = user32.GetWindowTextLengthW(hwnd)
    buf = ctypes.create_unicode_buffer(length + 1)
    user32.GetWindowTextW(hwnd, buf, length + 1)
    return int(hwnd), int(pid.value), buf.value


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
    """Compteur incrémenté à chaque copie. Le contenu n'est jamais lu."""
    return int(user32.GetClipboardSequenceNumber())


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


def user_display_name() -> str:
    NameDisplay = 3
    size = wintypes.ULONG(256)
    buf = ctypes.create_unicode_buffer(size.value)
    try:
        if secur32.GetUserNameExW(NameDisplay, buf, ctypes.byref(size)):
            return buf.value
    except OSError:
        pass
    return ""


def single_instance(name: str):
    """Mutex nommé : renvoie le handle, ou None si une instance tourne déjà."""
    handle = kernel32.CreateMutexW(None, False, name)
    if ctypes.get_last_error() == ERROR_ALREADY_EXISTS:
        return None
    return handle


def message_box(text: str, title: str = "Workprint", flags: int = MB_OK | MB_ICONINFO) -> int:
    return user32.MessageBoxW(None, text, title, flags | MB_TOPMOST)
