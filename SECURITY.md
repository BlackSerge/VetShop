# Política de seguridad

## Versiones con soporte

| Versión | Soporte |
|---|---|
| 2.x | Sí |
| 1.x | No (contiene fallos corregidos en la 2.0.0) |

## Cómo reportar una vulnerabilidad

No abras un issue público. Usa el reporte privado de GitHub: pestaña **Security** del repositorio →
**Report a vulnerability**. Incluye qué parte afecta (API, frontend, pagos, despliegue), los pasos para reproducirlo
y el impacto que crees que tiene.

Recibirás respuesta en unos días. Si se confirma, se corrige con una prueba de regresión, se publica en una versión
nueva y se anota en [`CHANGELOG.md`](CHANGELOG.md) y en [`docs/AUDITORIA.md`](docs/AUDITORIA.md).

Este es un proyecto de portfolio: la tienda desplegada usa Stripe en modo test y no procesa pagos reales. Aun así,
no hagas pruebas que afecten a otros usuarios ni a la disponibilidad del servicio.
