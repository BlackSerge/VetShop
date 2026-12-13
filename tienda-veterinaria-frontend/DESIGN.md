---
name: VetShop
description: Tienda veterinaria ordenada como una lámina viva: color saturado por categoría, orden de consulta.
colors:
  brand: "#5b21b6"
  brand-hover: "#4c1d95"
  brand-ink: "#5b21b6"
  brand-wash: "#ede7f8"
  on-brand: "#ffffff"
  paper: "#f7f3ff"
  sheet: "#ffffff"
  sunken: "#efe9fa"
  ink: "#1b1525"
  ink-soft: "#5d5470"
  ink-faint: "#8a8199"
  line: "rgb(27 21 37 / 0.12)"
  line-strong: "rgb(27 21 37 / 0.22)"
  ok: "#2f6b3a"
  ok-wash: "#e3efe4"
  warn: "#8a5a00"
  warn-wash: "#f6ecd6"
  danger: "#b42318"
  danger-wash: "#f9e3e1"
  highlight: "#ffd23f"
  badge: "#ffd23f"
  on-badge: "#3a2a00"
  plate-1: "#f2662a"
  plate-1-end: "#c2410c"
  plate-2: "#0f9488"
  plate-2-end: "#0b6e68"
  plate-3: "#e0337a"
  plate-3-end: "#b0215c"
  plate-4: "#2f6fe8"
  plate-4-end: "#1e4fc2"
  plate-5: "#8545ec"
  plate-5-end: "#6427c9"
  plate-6: "#17a34a"
  plate-6-end: "#127a39"
  plate-7: "#0a86c8"
  plate-7-end: "#06679c"
  plate-8: "#d97706"
  plate-8-end: "#a85a04"
typography:
  display:
    fontFamily: "Archivo, ui-sans-serif, system-ui, Segoe UI, Roboto, Noto Sans, sans-serif"
    fontSize: "clamp(2.4rem, 4.6vw, 3.9rem)"
    fontWeight: 800
    lineHeight: 1.02
    letterSpacing: "-0.03em"
  headline:
    fontFamily: "Archivo, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.875rem"
    fontWeight: 800
    letterSpacing: "-0.02em"
  title:
    fontFamily: "Archivo, ui-sans-serif, system-ui, sans-serif"
    fontSize: "17px"
    fontWeight: 700
    lineHeight: 1.375
    letterSpacing: "-0.02em"
  price:
    fontFamily: "Archivo, ui-sans-serif, system-ui, sans-serif"
    fontSize: "1.25rem"
    fontWeight: 800
    fontFeature: "tnum"
  body:
    fontFamily: "ui-sans-serif, system-ui, Segoe UI, Roboto, Noto Sans, Helvetica Neue, Arial, sans-serif"
    fontSize: "1rem"
    fontWeight: 400
    lineHeight: 1.5
  label:
    fontFamily: "ui-sans-serif, system-ui, Segoe UI, Roboto, Noto Sans, Helvetica Neue, Arial, sans-serif"
    fontSize: "11px"
    fontWeight: 700
rounded:
  sm: "8px"
  md: "14px"
  lg: "18px"
spacing:
  gutter-sm: "16px"
  gutter-md: "24px"
  gutter-lg: "32px"
  section: "56px"
  grid-gap: "16px"
  container: "1280px"
components:
  button-primary:
    backgroundColor: "{colors.brand}"
    textColor: "{colors.on-brand}"
    rounded: "{rounded.sm}"
    padding: "0 20px"
    height: "44px"
  button-primary-hover:
    backgroundColor: "{colors.brand-hover}"
  button-secondary:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 20px"
    height: "44px"
  button-secondary-hover:
    backgroundColor: "{colors.sunken}"
  button-danger:
    backgroundColor: "{colors.danger}"
    textColor: "{colors.on-brand}"
    rounded: "{rounded.sm}"
    padding: "0 16px"
    height: "40px"
  input:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.sm}"
    padding: "0 12px"
    height: "40px"
  nav-link:
    textColor: "{colors.ink-soft}"
    rounded: "{rounded.sm}"
    padding: "8px 12px"
  nav-link-active:
    backgroundColor: "{colors.brand-wash}"
    textColor: "{colors.brand-ink}"
  plate-tile:
    textColor: "{colors.on-brand}"
    rounded: "{rounded.md}"
    padding: "20px"
  featured-badge:
    backgroundColor: "{colors.badge}"
    textColor: "{colors.on-badge}"
    typography: "{typography.label}"
    rounded: "{rounded.sm}"
    padding: "4px 8px"
  product-card:
    backgroundColor: "{colors.sheet}"
    rounded: "{rounded.md}"
    padding: "16px"
  dialog:
    backgroundColor: "{colors.sheet}"
    textColor: "{colors.ink}"
    rounded: "{rounded.lg}"
    padding: "24px"
    width: "448px"
  row-action:
    textColor: "{colors.ink-soft}"
    rounded: "{rounded.sm}"
    size: "32px"
---

# Design System: VetShop

## Overview

**Creative North Star: "La lámina viva"**

La tienda conserva el orden de la lámina educativa de la consulta veterinaria, pero con vida: cada categoría tiene su propio color saturado, pintado como un degradado corto con un brillo suave, y su propio icono (hueso, pastilla, bañera…), de modo que se reconoce de un vistazo sin leer. El color es alegre; el orden no cambia: categorías asignadas por slug, cada producto identificado con su ficha (número «Nº 007» con el id real, precio y stock como datos). La superficie es papel lila muy claro de día y violeta casi negro de noche; la tinta violeta de imprenta marca enlaces, foco y la acción principal, y un rotulador amarillo subraya la palabra clave del titular.

La densidad es de tienda funcional: rejillas de 2 a 4 columnas, controles de 40–48px, bordes de 1px en tinta al 12 % en lugar de sombras. El panel `/admin-panel` usa el mismo mundo con más contención: superficies blancas, tablas que se leen como un índice y la marca solo en el estado activo de la navegación y en la acción principal; el color de categoría aparece allí solo como muestra pequeña.

Rechazos confirmados y ausentes del código: degradados fuera de los rellenos de categoría (ni en texto, ni en botones, ni en fondos de página), sombras de color, huellas decorativas, cristal y desenfoque de fondo, y la rejilla genérica de tarjetas icono-título-texto.

**Key Characteristics:**
- Papel lila (`paper`) de fondo, hojas blancas (`sheet`) encima, hundidos (`sunken`) para hover y zonas inertes.
- Ocho colores de categoría saturados, cada uno un par inicio/fin con icono propio, asignados por slug e iguales en tienda, panel e imágenes de ejemplo.
- Un único violeta de marca para acción, enlace y estado activo; el amarillo solo para el subrayado del titular y la etiqueta «Destacado».
- Cifras tabulares en precios, stock, recuentos y numeración.
- Todos los colores son variables CSS que cambian con la clase `.dark` en `<html>`; los componentes nunca preguntan por el tema.

## Colors

Paleta de imprenta con acentos vivos: papel lila neutro, tinta casi negra violácea, un violeta de marca, un amarillo de rotulador y ocho colores de categoría saturados.

### Primary
- **Violeta de imprenta** (`brand`): fondo de la acción principal (Añadir, Buscar, Crear cuenta, Reintentar), contador del carrito, selección de texto. Hover a `brand-hover`. En oscuro sube a #7c4ddb / hover #8f63e6.
- **Tinta violeta** (`brand-ink`): texto de marca sobre papel (enlaces, título de producto en hover, icono de «Todo el catálogo», estrellas de valoración, anillo de foco, caret). En claro coincide con `brand`; en oscuro se aclara a #c4b0f5 para mantener contraste.
- **Lavado violeta** (`brand-wash`): fondo del enlace de navegación activo y de los avatares de inicial. Oscuro: #2a2139.

### Secondary: colores de categoría
Cada categoría es un par saturado inicio → fin (`plate-N` → `plate-N-end`) que solo se pinta mediante su relleno de categoría: degradado lineal a 150° más un brillo blanco radial al 22 % arriba a la derecha, donde va el icono.
- **Naranja** (`plate-1`, Alimentos, icono hueso), **Verde azulado** (`plate-2`, Medicamentos, pastilla), **Fucsia** (`plate-3`, Higiene y cuidado, bañera), **Azul** (`plate-4`, Accesorios, etiqueta), **Violeta lúdico** (`plate-5`, Juguetes y enriquecimiento, pelota), **Verde** (`plate-6`, Suplementos y vitaminas, hoja), **Azul cielo** (`plate-7`, Equipamiento clínico pequeño, estetoscopio), **Ámbar** (`plate-8`, Servicios, latido).
- Contraste mínimo de 3:1 con el blanco en el color de inicio (texto en negrita grande); los colores de fin son más oscuros. No cambian con el tema. Una categoría desconocida recibe color e icono por hash del slug (`plateFor` en `src/features/products/plates.ts`).

### Tertiary: amarillo de rotulador
- **Rotulador** (`highlight`): banda del subrayado `.marker` bajo la palabra clave del titular. En oscuro baja a amarillo translúcido (rgb(232 185 35 / 0.4)) para no deslumbrar.
- **Etiqueta** (`badge` / `on-badge`): fondo y texto de la etiqueta «Destacado» sobre la imagen del producto; igual en ambos temas.

### Neutral
- **Papel lila** (`paper`): fondo de página, cabeceras fijas. Oscuro: #141019.
- **Hoja** (`sheet`): tarjetas, tablas, campos, pie, banda de destacados, diálogos. Oscuro: #1d1824.
- **Hundido** (`sunken`): hover de botones y filas, esqueletos de carga, campos de solo lectura, botón deshabilitado. Oscuro: #100c15.
- **Tinta** (`ink`): texto principal. Oscuro: #eee9f5.
- **Tinta suave** (`ink-soft`): texto secundario, navegación en reposo, cabeceras de tabla. Oscuro: #a79eb6.
- **Tinta tenue** (`ink-faint`): placeholders, numeración Nº, valores vacíos «—». Oscuro: #7d748c.
- **Línea** (`line`) y **línea fuerte** (`line-strong`): bordes de 1px de tarjetas y separadores; la fuerte en campos, botones secundarios y hover de tarjeta. Oscuro: tinta clara al 12 % y 24 %.

### Estados
- `ok` / `ok-wash`, `warn` / `warn-wash`, `danger` / `danger-wash`: solo estado (stock, validación, acciones destructivas, precio en oferta). Oscuro: #86c995, #e3b25c, #f97066 sobre lavados #1d2e21, #33291a, #3a1d1b.

### Named Rules
**The Plate Rule.** Cada categoría tiene un color y un icono fijos, asignados por slug con `plateFor` y nunca por posición; juntos la identifican y no se usan para nada más (ni estado ni adorno). El número 1–8 solo ordena y nunca se muestra. Es el único sitio donde se admite un degradado.

**The One Violet Rule.** El violeta es la única voz de acción: botón principal, enlace, estado activo y foco. Los estados usan `ok`, `warn` y `danger`, nunca el violeta.

**The Token-Only Rule.** Los componentes solo usan los tokens de `src/index.css` (`bg-paper`, `text-ink`…); la paleta cruda de Tailwind (`gray-*`, `purple-*`…) no aparece. La única copia literal de valores es la apariencia de Stripe en `CheckoutPage.tsx`, porque Stripe no lee variables CSS.

## Typography

**Display Font:** Archivo (variable 400–900, autoalojada en `public/fonts/archivo`, OFL), con la pila del sistema de respaldo.
**Body Font:** pila sans del sistema (`ui-sans-serif, system-ui, "Segoe UI", Roboto, "Noto Sans"…`).

**Character:** Archivo en peso extra negrita, con tracking negativo, hace de rotulación de lámina; el cuerpo en sans del sistema queda neutro y rápido.

### Hierarchy
- **Display** (800, clamp(2.4rem, 4.6vw, 3.9rem), 1.02, -0.03em): solo el titular de inicio, con la palabra clave subrayada con rotulador.
- **Headline** (800, 1.875rem): títulos de sección («Destacados») y de página del panel; 1.5rem en bloques secundarios.
- **Title** (700, 17px, 1.375): nombre de producto en tarjeta, máximo dos líneas. Los nombres de categoría sobre su color van en 800 de 1.125rem a 1.25rem en el índice, 1.5rem en la tarjeta sin imagen y 1.875rem en el detalle.
- **Price** (800, 1.25rem, tabular): precio en tarjeta; tachado previo en `ink-faint` 12px y precio de oferta en `danger`.
- **Body** (400, 1rem; 1.125rem con `leading-relaxed` en la entradilla de inicio, máximo ~28rem): texto corriente; 14px en controles, tablas y panel.
- **Label** (700, 11px, sin mayúsculas ni tracking): la etiqueta «Destacado».

`h1`, `h2` y `h3` heredan Archivo, `text-wrap: balance` y -0.02em desde la capa base; los párrafos usan `text-wrap: pretty`.

### Named Rules
**The Data Sheet Rule.** Toda cifra (precio, stock, recuento, Nº, KPI, paginación) lleva la utilidad `tabular`. La numeración de producto es `Nº` más el id real con tres dígitos, nunca un número inventado.

**The Marker Rule.** El énfasis del titular es el subrayado de rotulador `.marker` (una banda amarilla de corte seco del 62 % al 92 % de la línea), nunca texto en color ni en degradado.

## Layout

Contenedor centrado de 1280px (`max-w-7xl`) con márgenes laterales de 16, 24 y 32px según el ancho (`px-4 sm:px-6 lg:px-8`). Las secciones se separan con 56px verticales (`py-14`) y un cambio de superficie (`paper` a `sheet` con borde superior `line`), no con cortes decorativos.

- **Inicio:** rejilla de 12 columnas en escritorio; titular y buscador en 5, índice de categorías en 7 (rejilla de 2 o 3 columnas, campos 4:3, separación 12px). Debajo, la banda de destacados en hoja.
- **Catálogo:** rejilla de productos de 2, 3 y 4 columnas (`md`, `lg`) con separación de 16px.
- **Cabecera:** fija, 64px de alto, opaca; navegación completa desde `lg`, menú desplegable en móvil.
- **Panel:** barra lateral fija de 256px desde `lg` (deslizante en móvil), cabecera fija y opaca de 64px, KPI en 4 columnas, gráfica en 2/3 y lista de más vendidos en 1/3.

## Elevation & Depth

Plano en reposo: la profundidad la dan las superficies tonales (`paper`, `sheet`, `sunken`) y los bordes de 1px. Las sombras son neutras (tinta, nunca color) y aparecen solo como respuesta o para lo que flota. Las cabeceras fijas son opacas: sin cristal ni desenfoque de fondo.

### Shadow Vocabulary
- **Raise** (`--shadow-raise`): hover de la tarjeta de producto y la etiqueta «Destacado» sobre la imagen.
- **Float** (`--shadow-float`): diálogo de confirmación, tooltip de la gráfica y hover del campo de categoría.

Los valores claros y oscuros viven en `.impeccable/design.json`.

### Named Rules
**The Flat-At-Rest Rule.** Ninguna tarjeta ni campo lleva sombra en reposo; una sombra significa hover o capa flotante.

## Shapes

Esquinas suaves en tres pasos: 8px (`sm`) para todo control (botones, campos, enlaces de navegación, chips, acciones de fila, etiqueta «Destacado»), 14px (`md`) para tarjetas, campos de categoría, tablas y bloques, y 18px (`lg`) solo para diálogos. Los puntos de estado, el contador del carrito y los avatares son círculos; la muestra de color de categoría es un cuadrado de 10px con 2px de radio (12px con 3px en filtros y tablas del panel). Bordes siempre de 1px; discontinuo (`line-strong`) solo en estados vacíos.

La marca (`BrandMark`) es una lámina violeta redondeada con la «V» calada y una pestaña de archivo.

## Components

### Buttons
Tactiles y sobrios: color plano, sin elevación.
- **Shape:** 8px.
- **Primary:** `brand` con texto `on-brand`, 600, 14–16px; altura 40px (tarjeta, diálogos), 44px (bloques) o 48px (buscador, checkout).
- **Hover / Focus:** fondo a `brand-hover` en 200ms; foco con contorno de 2px `brand-ink` y desfase de 2px (global).
- **Secondary:** borde `line-strong`, texto `ink`, hover `sunken`.
- **Danger:** `danger` con texto blanco, hover al 90 % de opacidad; solo en confirmaciones destructivas.
- **Disabled:** fondo `sunken`, texto `ink-faint`, cursor no permitido.
- **Icon button:** 40×40px, `ink-soft`, hover `sunken` + `ink`; en tablas, 32×32px con icono de 16px (`RowAction`), variante peligro con hover `danger-wash`.

### Cards / Containers
- **Corner Style:** 14px.
- **Background:** `sheet` sobre `paper` (o `paper` sobre la banda `sheet`).
- **Shadow Strategy:** ver Elevation; `raise` en hover de la tarjeta de producto.
- **Border:** 1px `line`, a `line-strong` en hover.
- **Internal Padding:** 16px (tarjeta de producto), 20px (KPI y paneles), 24–32px (bloques de llamada).

### Inputs / Fields
- **Style:** fondo `sheet`, borde 1px `line-strong`, 8px, 40px de alto (48px en el buscador de inicio), placeholder `ink-faint`.
- **Focus:** el borde pasa a `brand`, sin halo.
- **Error / Disabled:** `aria-invalid` pone el borde en `danger` y el mensaje en `danger` 14px debajo; deshabilitado al 60 %; solo lectura en `sunken`. Etiqueta 14px 500 en `ink` encima, separada 6px.

### Navigation
- **Tienda:** enlaces de 15px 500 en `ink-soft`, hover `sunken` + `ink`, activo `brand-wash` + `brand-ink`. Cabecera fija y opaca sobre `paper` con borde inferior `line`.
- **Panel:** barra lateral en `sheet` con borde derecho; enlaces de 14px con icono de 18px y los mismos tres estados. Cabecera fija y opaca sobre `paper`.
- **Paginación:** botones cuadrados de 36px y resumen tabular en `ink-soft`.
- **Pie:** hoja con borde superior, marca y enlaces. La línea «Desarrollado con mucho ❤️ para Daniela» es una excepción aprobada por el propietario; no es un patrón para otros textos.

### Campo de categoría (signature)
Enlace del índice de categorías en inicio: campo 4:3 con el relleno de su categoría, 14px de radio, 16px de relleno (20px desde `sm`), texto blanco. Icono de la categoría arriba a la derecha (32px, 40px desde `sm`, blanco al 90 %) y nombre en Archivo 800 abajo con flecha que aparece al hover. Hover: el campo sube 2px y gana `float`; el icono gira -6° y escala a 1.1; todo en 300ms con `ease-out-expo`. El último campo, «Todo el catálogo», es una hoja con borde `line-strong`, icono de rejilla y flecha en `brand-ink`, y hover `sunken`.

### Ficha de producto
Tarjeta con imagen cuadrada; sin imagen, el campo se pinta con el relleno de su categoría, icono arriba a la derecha y nombre de la categoría abajo (también en el detalle, a mayor tamaño). Las imágenes de ejemplo (`placeholder_*.svg`) usan el mismo degradado y brillo de su categoría, sin rótulos. La etiqueta «Destacado» va arriba a la derecha en `badge` / `on-badge`, 11px 700, 8px de radio y `raise`. Debajo: muestra de color + categoría y `Nº` tabular, nombre, valoración (estrella en `brand-ink`), precio y `StockLabel`, y el botón «Añadir» a ancho completo.

### Etiqueta de stock
Punto de 6px en `currentColor` más texto 12px 600: «En stock» (`ok`), «Quedan N» (`warn`, con 5 o menos) y «Agotado» (`danger`). Nunca solo color. Los booleanos de las tablas del panel usan el mismo patrón («Sí» en `ok`, «No» en `ink-faint`).

### Tabla del panel
Hoja con borde y 14px de radio; cabecera en `sunken` al 60 % con etiquetas 12px 600 `ink-soft`; filas de 14px separadas por `line`, hover `sunken` al 60 %, números tabulares, vacíos como «—»; acciones de fila alineadas a la derecha.

### Diálogo de confirmación
Velo de tinta oscura al 55 %, hoja de 448px con 18px de radio, borde `line` y sombra `float`; entra subiendo 12px en 280ms. Cancelar (secundario) y confirmar (`danger` o `brand` según el tono).

### Ayuda por WhatsApp
Una línea de 14px en `ink-soft` con la pregunta y el enlace «Escríbenos por WhatsApp» en `brand-ink` 600 con icono de 16px. Solo en superficies de problema (error de pago en el checkout, página de pago completado, pedidos del perfil) y nunca flotante; no se pinta si no hay número configurado.

### Movimiento
Curva única `ease-out-expo` (cubic-bezier(0.16, 1, 0.3, 1)); 200ms para color, 300ms para elevación, desplazamiento y el giro del icono de categoría, 500ms para el zoom de imagen (1.03). El cambio de tema es un único fundido de la página con View Transitions (320ms) que desactiva las transiciones propias durante el cambio. Las animaciones respetan `prefers-reduced-motion`.

## Do's and Don'ts

### Do:
- **Do** usar solo los tokens de `src/index.css` mediante sus utilidades (`bg-paper`, `text-ink-soft`, `border-line`).
- **Do** obtener el relleno y el icono de una categoría con `plateFor(slug)` (`bgClass`, `Icon`), y mostrar siempre el nombre de la categoría junto al color.
- **Do** poner `tabular` en toda cifra y mostrar el stock con punto más texto.
- **Do** usar 8px de radio en controles, 14px en tarjetas y 18px solo en diálogos.
- **Do** dar profundidad con superficies y bordes de 1px; sombra solo en hover (`raise`) o en capas flotantes (`float`).
- **Do** reservar el violeta para acción, enlace, estado activo y foco, y el amarillo para el subrayado del titular y «Destacado».

### Don't:
- **Don't** usar degradados fuera de los rellenos de categoría: ni texto en degradado, ni botones, ni fondos de página; tampoco sombras de color, brillos fuera del relleno de categoría ni superficies de cristal o desenfoque de fondo.
- **Don't** usar los colores o iconos de categoría para estados o adornos ni asignarlos por posición.
- **Don't** mostrar el número de orden de la categoría ni rótulos «Lámina NN».
- **Don't** usar la paleta cruda de Tailwind ni valores hexadecimales en los componentes (salvo la apariencia de Stripe).
- **Don't** añadir huellas decorativas ni rejillas genéricas de tarjetas icono-título-texto; un icono de categoría va siempre con su color y su nombre.
- **Don't** añadir rótulos en mayúsculas espaciadas.
