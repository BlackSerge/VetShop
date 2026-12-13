---
name: VetShop
description: Tienda veterinaria ordenada como la lámina educativa de la consulta.
colors:
  brand: "#5b21b6"
  brand-hover: "#4c1d95"
  brand-ink: "#5b21b6"
  brand-wash: "#ede7f8"
  on-brand: "#ffffff"
  paper: "#f5f2fa"
  sheet: "#ffffff"
  sunken: "#ece7f4"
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
  plate-1: "#4f6b42"
  plate-2: "#9a6212"
  plate-3: "#b4472f"
  plate-4: "#35607e"
  plate-5: "#6b3f7e"
  plate-6: "#2a6b66"
  plate-7: "#8a4126"
  plate-8: "#646424"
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
    letterSpacing: "0.14em"
rounded:
  sm: "6px"
  md: "10px"
  lg: "14px"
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

**Creative North Star: "La lámina de la consulta"**

La tienda se ordena como la lámina educativa colgada en una consulta veterinaria: cada categoría es un campo de color plano con su número de lámina («Lámina 01»…) y cada producto es una pieza identificada con su ficha (número «Nº 007» con el id real, precio y stock como datos). La superficie es papel mate lila claro de día y violeta casi negro de noche; la tinta violeta de imprenta marca títulos destacados, enlaces y la acción principal.

La densidad es de tienda funcional: rejillas de 2 a 4 columnas, controles de 40–48px, bordes de 1px en tinta al 12 % en lugar de sombras. El panel `/admin-panel` usa el mismo mundo con más contención: superficies blancas, tablas que se leen como un índice y la marca solo en el estado activo de la navegación y en la acción principal.

Rechazos confirmados por el contrato de dirección y ausentes del código: degradados, sombras de color, huellas decorativas, cristal y brillos, y la rejilla de tarjetas idénticas con iconos.

**Key Characteristics:**
- Papel lila (`paper`) de fondo, hojas blancas (`sheet`) encima, hundidos (`sunken`) para hover y zonas inertes.
- Ocho colores de lámina planos, asignados por slug de categoría, iguales en tienda, panel e imágenes de ejemplo.
- Un único violeta de marca para acción, enlace y estado activo.
- Cifras tabulares en precios, stock, recuentos y numeración.
- Todos los colores son variables CSS que cambian con la clase `.dark` en `<html>`; los componentes nunca preguntan por el tema.

## Colors

Paleta de imprenta: papel lila neutro, tinta casi negra violácea, un violeta de marca y ocho tintas de lámina apagadas.

### Primary
- **Violeta de imprenta** (`brand`): fondo de la acción principal (Añadir, Buscar, Crear cuenta, Reintentar), contador del carrito, selección de texto. Hover a `brand-hover`. En oscuro sube a #7c4ddb / hover #8f63e6.
- **Tinta violeta** (`brand-ink`): texto de marca sobre papel (enlaces, título de producto en hover, palabra destacada del titular, anillo de foco, caret). En claro coincide con `brand`; en oscuro se aclara a #c4b0f5 para mantener contraste.
- **Lavado violeta** (`brand-wash`): fondo del enlace de navegación activo y de los avatares de inicial. Oscuro: #2a2139.

### Secondary: láminas de categoría
- **Musgo** (`plate-1`, Alimentos), **Ocre** (`plate-2`, Medicamentos), **Coral** (`plate-3`, Higiene y cuidado), **Pizarra** (`plate-4`, Accesorios), **Ciruela** (`plate-5`, Juguetes y enriquecimiento), **Verde azulado** (`plate-6`, Suplementos y vitaminas), **Teja** (`plate-7`, Equipamiento clínico pequeño), **Oliva** (`plate-8`, Servicios). Todas con contraste AA para texto blanco; no cambian con el tema. Una categoría desconocida recibe lámina por hash del slug (`plateFor` en `src/features/products/plates.ts`).

### Neutral
- **Papel lila** (`paper`): fondo de página, cabecera fija. Oscuro: #141019.
- **Hoja** (`sheet`): tarjetas, tablas, campos, pie, banda de destacados, diálogos. Oscuro: #1d1824.
- **Hundido** (`sunken`): hover de botones y filas, esqueletos de carga, campos de solo lectura, botón deshabilitado. Oscuro: #100c15.
- **Tinta** (`ink`): texto principal. Oscuro: #eee9f5.
- **Tinta suave** (`ink-soft`): texto secundario, navegación en reposo, cabeceras de tabla. Oscuro: #a79eb6.
- **Tinta tenue** (`ink-faint`): placeholders, numeración Nº, valores vacíos «—». Oscuro: #7d748c.
- **Línea** (`line`) y **línea fuerte** (`line-strong`): bordes de 1px de tarjetas y separadores; la fuerte en campos, botones secundarios y hover de tarjeta. Oscuro: tinta clara al 12 % y 24 %.

### Estados
- `ok` / `ok-wash`, `warn` / `warn-wash`, `danger` / `danger-wash`: solo estado (stock, validación, acciones destructivas, precio en oferta). Oscuro: #86c995, #e3b25c, #f97066 sobre lavados #1d2e21, #33291a, #3a1d1b.

### Named Rules
**The Plate Rule.** Un color de lámina identifica una categoría y nada más: se asigna por slug con número fijo, nunca por posición, y no se usa como estado ni como adorno.

**The One Violet Rule.** El violeta es la única voz de acción: botón principal, enlace, estado activo y foco. Los estados usan `ok`, `warn` y `danger`, nunca el violeta.

**The Token-Only Rule.** Los componentes solo usan los tokens de `src/index.css` (`bg-paper`, `text-ink`…); la paleta cruda de Tailwind (`gray-*`, `purple-*`…) no aparece. La única copia literal de valores es la apariencia de Stripe en `CheckoutPage.tsx`, porque Stripe no lee variables CSS.

## Typography

**Display Font:** Archivo (variable 400–900, autoalojada en `public/fonts/archivo`, OFL), con la pila del sistema de respaldo.
**Body Font:** pila sans del sistema (`ui-sans-serif, system-ui, "Segoe UI", Roboto, "Noto Sans"…`).

**Character:** Archivo en peso extra negrita, con tracking negativo, hace de rotulación de lámina; el cuerpo en sans del sistema queda neutro y rápido.

### Hierarchy
- **Display** (800, clamp(2.4rem, 4.6vw, 3.9rem), 1.02, -0.03em): solo el titular de inicio.
- **Headline** (800, 1.875rem): títulos de sección («Destacados») y de página del panel; 1.5rem en bloques secundarios.
- **Title** (700, 17px, 1.375): nombre de producto en tarjeta, máximo dos líneas. Los nombres de categoría en lámina van en 800 de 1.125rem a 1.375rem.
- **Price** (800, 1.25rem, tabular): precio en tarjeta; tachado previo en `ink-faint` 12px y precio de oferta en `danger`.
- **Body** (400, 1rem; 1.125rem con `leading-relaxed` en la entradilla de inicio, máximo ~28rem): texto corriente; 14px en controles, tablas y panel.
- **Label** (700, 11–12px, 0.12–0.14em, mayúsculas): solo el número de lámina («LÁMINA 01») sobre su campo de color.

`h1`, `h2` y `h3` heredan Archivo, `text-wrap: balance` y -0.02em desde la capa base; los párrafos usan `text-wrap: pretty`.

### Named Rules
**The Data Sheet Rule.** Toda cifra (precio, stock, recuento, Nº, KPI, paginación) lleva la utilidad `tabular`. La numeración de producto es `Nº` más el id real con tres dígitos, nunca un número inventado.

## Layout

Contenedor centrado de 1280px (`max-w-7xl`) con márgenes laterales de 16, 24 y 32px según el ancho (`px-4 sm:px-6 lg:px-8`). Las secciones se separan con 56px verticales (`py-14`) y un cambio de superficie (`paper` a `sheet` con borde superior `line`), no con cortes decorativos.

- **Inicio:** rejilla de 12 columnas en escritorio; titular y buscador en 5, índice de láminas en 7 (rejilla de 2 o 3 columnas, campos 4:3, separación 12px). Debajo, la banda de destacados en hoja.
- **Catálogo:** rejilla de productos de 2, 3 y 4 columnas (`md`, `lg`) con separación de 16px.
- **Cabecera:** fija, 64px de alto; navegación completa desde `lg`, menú desplegable en móvil.
- **Panel:** barra lateral fija de 256px desde `lg` (deslizante en móvil), cabecera fija de 64px, KPI en 4 columnas, gráfica en 2/3 y lista de más vendidos en 1/3.

## Elevation & Depth

Plano en reposo: la profundidad la dan las superficies tonales (`paper`, `sheet`, `sunken`) y los bordes de 1px. Las sombras son neutras (tinta, nunca color) y aparecen solo como respuesta o para lo que flota.

### Shadow Vocabulary
- **Raise** (`--shadow-raise`): hover de la tarjeta de producto y la etiqueta «Destacado» sobre la imagen.
- **Float** (`--shadow-float`): diálogo de confirmación, tooltip de la gráfica y hover del campo de lámina.

Los valores claros y oscuros viven en `.impeccable/design.json`.

### Named Rules
**The Flat-At-Rest Rule.** Ninguna tarjeta ni campo lleva sombra en reposo; una sombra significa hover o capa flotante.

## Shapes

Esquinas moderadas en tres pasos: 6px (`sm`) para todo control (botones, campos, enlaces de navegación, chips, acciones de fila), 10px (`md`) para tarjetas, láminas, tablas y bloques, y 14px (`lg`) solo para diálogos. Los puntos de estado y el contador del carrito son círculos; la muestra de color de categoría en la tarjeta es un cuadrado de 10px con 2px de radio. Bordes siempre de 1px; discontinuo (`line-strong`) solo en estados vacíos.

La marca (`BrandMark`) es una lámina violeta redondeada con la «V» calada y una pestaña de archivo.

## Components

### Buttons
Tactiles y sobrios: color plano, sin elevación.
- **Shape:** 6px.
- **Primary:** `brand` con texto `on-brand`, 600, 14–16px; altura 40px (tarjeta, diálogos), 44px (bloques) o 48px (buscador, checkout).
- **Hover / Focus:** fondo a `brand-hover` en 200ms; foco con contorno de 2px `brand-ink` y desfase de 2px (global).
- **Secondary:** borde `line-strong`, texto `ink`, hover `sunken`.
- **Danger:** `danger` con texto blanco, hover al 90 % de opacidad; solo en confirmaciones destructivas.
- **Disabled:** fondo `sunken`, texto `ink-faint`, cursor no permitido.
- **Icon button:** 40×40px, `ink-soft`, hover `sunken` + `ink`; en tablas, 32×32px con icono de 16px (`RowAction`), variante peligro con hover `danger-wash`.

### Cards / Containers
- **Corner Style:** 10px.
- **Background:** `sheet` sobre `paper` (o `paper` sobre la banda `sheet`).
- **Shadow Strategy:** ver Elevation; `raise` en hover de la tarjeta de producto.
- **Border:** 1px `line`, a `line-strong` en hover.
- **Internal Padding:** 16px (tarjeta de producto), 20px (KPI y paneles), 24–32px (bloques de llamada).

### Inputs / Fields
- **Style:** fondo `sheet`, borde 1px `line-strong`, 6px, 40px de alto (48px en el buscador de inicio), placeholder `ink-faint`.
- **Focus:** el borde pasa a `brand`, sin halo.
- **Error / Disabled:** `aria-invalid` pone el borde en `danger` y el mensaje en `danger` 14px debajo; deshabilitado al 60 %; solo lectura en `sunken`. Etiqueta 14px 500 en `ink` encima, separada 6px.

### Navigation
- **Tienda:** enlaces de 15px 500 en `ink-soft`, hover `sunken` + `ink`, activo `brand-wash` + `brand-ink`. Cabecera fija sobre `paper` con borde inferior `line`.
- **Panel:** barra lateral en `sheet` con borde derecho; enlaces de 14px con icono de 18px y los mismos tres estados.
- **Paginación:** botones cuadrados de 36px y resumen tabular en `ink-soft`.

### Campo de lámina (signature)
Enlace del índice de categorías en inicio: campo plano 4:3 en el color de lámina, 10px de radio, número «LÁMINA 0N» arriba en blanco al 80 % y nombre de categoría en Archivo 800 abajo con flecha que aparece al hover. Hover: sube 2px y gana `float` en 300ms con `ease-out-expo`. El último campo, «Todo el catálogo», es una hoja con borde `line-strong`.

### Ficha de producto
Tarjeta con imagen cuadrada; sin imagen o con imagen de ejemplo, el campo se pinta en el color de lámina con número y categoría. Debajo: muestra de color + categoría y `Nº` tabular, nombre, valoración, precio y `StockLabel`, y el botón «Añadir» a ancho completo.

### Etiqueta de stock
Punto de 6px en `currentColor` más texto 12px 600: «En stock» (`ok`), «Quedan N» (`warn`, con 5 o menos) y «Agotado» (`danger`). Nunca solo color. Los booleanos de las tablas del panel usan el mismo patrón («Sí» en `ok`, «No» en `ink-faint`).

### Tabla del panel
Hoja con borde y 10px de radio; cabecera en `sunken` al 60 % con etiquetas 12px 600 `ink-soft`; filas de 14px separadas por `line`, hover `sunken` al 60 %, números tabulares, vacíos como «—»; acciones de fila alineadas a la derecha.

### Diálogo de confirmación
Velo de tinta oscura al 55 %, hoja de 448px con 14px de radio, borde `line` y sombra `float`; entra subiendo 12px en 280ms. Cancelar (secundario) y confirmar (`danger` o `brand` según el tono).

### Movimiento
Curva única `ease-out-expo` (cubic-bezier(0.16, 1, 0.3, 1)); 200ms para color, 300ms para elevación y desplazamiento, 500ms para el zoom de imagen (1.03). El cambio de tema es un único fundido de la página con View Transitions (320ms) que desactiva las transiciones propias durante el cambio. Las animaciones respetan `prefers-reduced-motion`.

## Do's and Don'ts

### Do:
- **Do** usar solo los tokens de `src/index.css` mediante sus utilidades (`bg-paper`, `text-ink-soft`, `border-line`).
- **Do** obtener el color y el número de una categoría con `plateFor(slug)`.
- **Do** poner `tabular` en toda cifra y mostrar el stock con punto más texto.
- **Do** usar 6px de radio en controles, 10px en tarjetas y 14px solo en diálogos.
- **Do** dar profundidad con superficies y bordes de 1px; sombra solo en hover (`raise`) o en capas flotantes (`float`).
- **Do** reservar el violeta para acción, enlace, estado activo y foco.

### Don't:
- **Don't** usar degradados, sombras de color, brillos ni superficies de cristal.
- **Don't** usar los colores de lámina para estados o adornos ni asignarlos por posición.
- **Don't** usar la paleta cruda de Tailwind ni valores hexadecimales en los componentes (salvo la apariencia de Stripe).
- **Don't** añadir huellas decorativas ni rejillas de tarjetas idénticas con iconos.
- **Don't** añadir rótulos en mayúsculas espaciadas fuera del número de lámina.
