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

THESIS: La tienda ordenada como la lámina educativa de la consulta veterinaria: cada categoría es un campo de color
plano con su número de lámina y cada producto una pieza identificada con su ficha. Rechaza el degradado azul-morado,
las huellas decorativas, las sombras de color y la rejilla de tarjetas idénticas con iconos.

OWN-WORLD: Papel mate lila claro (de día) y violeta casi negro bajo la lámpara de la consulta (de noche); tinta violeta
de imprenta para títulos, enlaces y acción principal; cuatro colores de lámina planos y apagados (musgo, ocre, coral,
pizarra) que identifican categorías; texto en tinta casi negra; esquinas moderadas, bordes de 1px en tinta al 12 %;
cifras tabulares; numeración «Nº» con el id real del producto; nada de cristal, brillos ni degradados.

STORY: El visitante entiende en un vistazo qué vende la tienda y cómo está ordenada, cree en precios y stock porque se
muestran como datos de ficha, y añade al carrito sin salir del listado. El staff lee el panel como un índice.

FIRST VIEWPORT: Izquierda (5/12): titular corto en tinta violeta, una línea de apoyo y el buscador funcional con su
botón. Derecha (7/12): el índice de categorías como lámina de campos de color numerados (Lámina 01…) con el nombre y el
recuento de productos, cada campo enlaza al catálogo filtrado. Debajo, sin corte de sección, la primera fila de
productos con «Añadir» real.

FORM: Lámina educativa de consulta, candidata 7 de 7 de la lista fundamentada; seed:9a8c0cb485858ac3

Signature interaction: el cambio de tema es un único fundido con View Transitions (toda la lámina cambia a la vez);
los campos de lámina responden al hover elevando su tinta, sin rebotes.

FINISH: unreviewed and undocumented is unfinished; this build ends with the finish review, the verdict, DESIGN.md, and every shipping raster carrying its provenance
