---
version: 1
slug: "src-app-tsx"
primary_target: "src/App.tsx"
related_targets: ["src/pages/HomePage.tsx"]
---

# Surface brief: VetShop (tienda y panel)

Scope: toda la aplicación web. Tienda pública en modo Persuade (inicio) y Operate (catálogo, carrito, checkout,
cuenta); panel `/admin-panel` en modo Operate, mismo mundo con más contención.

Audiencia y tarea: dueños de mascotas que buscan, comparan y pagan (móvil y escritorio); staff que gestiona
catálogo, stock, categorías y usuarios a diario; reclutadores que evalúan la calidad. Restricciones: contratos de API
intactos, sin dependencias nuevas sin justificar, morado como color de marca, sin afirmaciones inventadas.

## Direction contract

THESIS: Una tienda ordenada y alegre («Lámina viva»): cada categoría es un campo de color saturado con su icono y su nombre, y cada producto una pieza identificada con su ficha. Rechaza el degradado azul-morado genérico, las huellas decorativas, el cristal y la rejilla de tarjetas idénticas con iconos sueltos.

OWN-WORLD: Papel lila luminoso (de día) y violeta casi negro (de noche); tinta violeta para acción y enlaces; ocho colores de categoría saturados con degradado suave y brillo, cada uno con su icono; subrayado de rotulador amarillo en la palabra clave del titular y etiqueta «Destacado» amarilla; esquinas redondeadas (8/14/18 px); cifras tabulares y «Nº» con el id real; degradados solo dentro de los campos de categoría, sin cristal ni texto degradado.

STORY: El visitante entiende en un vistazo qué vende la tienda y cómo está ordenada, cree en precios y stock porque se
muestran como datos de ficha, y añade al carrito sin salir del listado. El staff lee el panel como un índice.

FIRST VIEWPORT: Izquierda (5/12): titular corto con la palabra clave subrayada en amarillo, una línea de apoyo y el buscador funcional con su botón. Derecha (7/12): las categorías como campos de color con icono y nombre, más el acceso a todo el catálogo; cada campo enlaza al catálogo filtrado. Debajo, la primera fila de productos destacados con «Añadir» real.

FORM: Lámina educativa de consulta (candidata 7 de 7 de la lista fundamentada), avivada a petición del propietario como «Lámina viva» (opción B de la ronda de estilos del 2026-12-13); seed:9a8c0cb485858ac3

Signature interaction: el cambio de tema es un único fundido con View Transitions (toda la lámina cambia a la vez);
los campos de lámina responden al hover elevando su tinta, sin rebotes.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
