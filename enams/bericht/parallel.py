"""Unabhängige Aufgaben (Diagramme des Berichts) auf mehrere Prozesse verteilen (ab Programmversion 0.31.0).

Die Prozesse entstehen mit fork: Sie sehen die Messdaten des Berichts, ohne dass diese kopiert oder übertragen werden;
zurück kommt nur das Ergebnis. Wo es fork nicht gibt (Windows), bei nur einem Prozess oder wenn ein Prozess abbricht
(z. B. Speicher knapp), rechnet das Programm nacheinander. Das Ergebnis ist in allen Fällen gleich."""
from __future__ import annotations
import multiprocessing, os, warnings
from collections.abc import Callable
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool

_AUFGABEN: list[Callable] = []                       # nur während ausfuehren gesetzt; die Prozesse erben sie über fork


def _eine(i: int):
    return _AUFGABEN[i]()


def anzahl_prozesse(gewuenscht: int, aufgaben: int) -> int:
    """Höchstens so viele Prozesse wie gewünscht, wie Aufgaben und wie Prozessorkerne, die das Programm nutzen darf."""
    if "fork" not in multiprocessing.get_all_start_methods():
        return 1
    kerne = len(os.sched_getaffinity(0)) if hasattr(os, "sched_getaffinity") else os.cpu_count() or 1
    return max(1, min(int(gewuenscht), aufgaben, kerne))


def ausfuehren(aufgaben: list[Callable], prozesse: int) -> list:
    """Ergebnisse der Aufgaben in ihrer Reihenfolge. Ein Fehler in einer Aufgabe wird wie sonst weitergereicht."""
    global _AUFGABEN
    n = anzahl_prozesse(prozesse, len(aufgaben))
    if n <= 1:
        return [f() for f in aufgaben]
    _AUFGABEN = list(aufgaben)
    try:
        with warnings.catch_warnings():              # fork neben den Rechen-Threads von numpy: hier unbedenklich
            warnings.filterwarnings("ignore", message=".*multi-threaded.*fork", category=DeprecationWarning)
            with ProcessPoolExecutor(n, mp_context=multiprocessing.get_context("fork")) as pool:
                return list(pool.map(_eine, range(len(aufgaben))))
    except (BrokenProcessPool, OSError):
        return [f() for f in aufgaben]
    finally:
        _AUFGABEN = []
