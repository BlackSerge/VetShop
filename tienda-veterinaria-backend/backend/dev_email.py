"""Correo de desarrollo: se imprime en la consola del servidor, legible y sin enviar nada."""

import re

from django.core.mail.backends.console import EmailBackend
from django.utils.html import strip_tags


class ReadableConsoleEmailBackend(EmailBackend):
    """Como el backend de consola de Django, pero decodificado.

    El original imprime el mensaje en quoted-printable: parte las líneas con `=` y escribe `=3D` en lugar de `=`,
    de modo que un enlace de restablecimiento no se puede copiar. Este lista los enlaces enteros.
    """

    def write_message(self, message):
        html = next((content for content, mimetype in getattr(message, "alternatives", []) if mimetype == "text/html"), "")
        text = (message.body or strip_tags(html)).strip()
        lines = [f"Asunto: {message.subject}", f"Para: {', '.join(message.to)}", "", text]
        links = re.findall(r'href="([^"]+)"', html)
        if links:
            lines += ["", "Enlaces:", *links]
        self.stream.write("\n".join(lines) + "\n")
