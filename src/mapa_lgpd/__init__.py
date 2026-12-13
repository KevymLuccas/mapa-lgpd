"""mapa-lgpd: varredura e inventário de dados pessoais brasileiros para a LGPD."""

__version__ = "0.1.0"

from mapa_lgpd.detectores import Achado, analisar  # noqa: E402

__all__ = ["Achado", "analisar", "__version__"]
