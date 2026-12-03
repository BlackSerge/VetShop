"""El correo de desarrollo imprime el mensaje legible y con los enlaces completos."""

from django.core.mail import send_mail


def test_the_console_email_lists_the_complete_links(settings, capsys):
    settings.EMAIL_BACKEND = "backend.dev_email.ReadableConsoleEmailBackend"
    link = "http://localhost:5173/restablecer-contrasena?uid=NA&token=abc-123"
    send_mail("Restablecer", "", "VetShop <no-reply@localhost>", ["ana@example.com"],
              html_message=f'<p>Hola Ana</p><a href="{link}">Restablecer</a>')
    out = capsys.readouterr().out
    assert "Asunto: Restablecer" in out and "Para: ana@example.com" in out
    assert "Hola Ana" in out
    assert link in out
    assert "=3D" not in out


def test_the_console_email_prints_the_plain_text_body_when_there_is_no_html(settings, capsys):
    settings.EMAIL_BACKEND = "backend.dev_email.ReadableConsoleEmailBackend"
    send_mail("Aviso", "Texto sin HTML", "VetShop <no-reply@localhost>", ["ana@example.com"])
    out = capsys.readouterr().out
    assert "Texto sin HTML" in out and "Enlaces:" not in out
