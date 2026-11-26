def crash_point(name: str) -> None:
    """Punto de interrupción para pruebas: en producción no hace nada.

    Los tests lo sustituyen por una función que lanza una BaseException que imita
    la muerte del proceso (no la capturan los `except Exception`).
    """
