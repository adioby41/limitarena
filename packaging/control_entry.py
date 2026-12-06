import os
import sys

# окно без консоли (--windowed): вывода нет — печать в никуда, а не ошибка
if sys.stdout is None:
    sys.stdout = open(os.devnull, "w", encoding="utf-8")
if sys.stderr is None:
    sys.stderr = open(os.devnull, "w", encoding="utf-8")

from limit_arena.control.__main__ import main

if __name__ == "__main__":
    main()
