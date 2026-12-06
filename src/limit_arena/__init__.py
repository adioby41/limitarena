"""LIMIT Арена."""
# Версия: ЭТАП.СБОРКА — этап в файле VERSION (0.9 — испытания, 1.0 — первый боевой выпуск),
# сборка — номер сборки CI по порядку. При сборке CI пишет её в _version.py.
try:
    from ._version import __version__
except ImportError:                              # запуск из исходников
    __version__ = "dev"
