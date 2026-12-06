"""Запрет сна и отключения дисплея, пока программа открыта (ТЗ п. 9.3).

Права администратора не нужны; после выхода из программы запрет снимается сам.
Закрытие крышки этим не отменить — для него limit_power.bat.
"""
from __future__ import annotations

import sys

ES_CONTINUOUS = 0x80000000
ES_SYSTEM_REQUIRED = 0x00000001
ES_DISPLAY_REQUIRED = 0x00000002


def keep_awake() -> bool:
    if sys.platform != "win32":
        return False
    import ctypes
    res = ctypes.windll.kernel32.SetThreadExecutionState(
        ES_CONTINUOUS | ES_SYSTEM_REQUIRED | ES_DISPLAY_REQUIRED)
    return bool(res)
