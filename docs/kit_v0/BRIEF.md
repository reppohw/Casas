# Sistema para analizar y comparar pisos (Madrid)

## Objetivo
Le paso el enlace de un anuncio de Idealista y el sistema:
1. Extrae los datos, las fotos y el plano del anuncio.
2. Busca el inmueble en el Catastro y calcula orientación y horas de sol por ventana.
3. Genera un plano editable a escala para probar distribuciones.
4. Añade una fila a un Excel comparativo con todos los pisos.

Uso: Mac, en Claude Code, un piso por comando ("analiza <url>"). Cada piso en su carpeta.
Numera las versiones del sistema (v1, v2…) y en cada entrega da los comandos de terminal para descomprimir, instalar y ejecutar.

## 1. Extracción del anuncio
- Idealista bloquea las peticiones automáticas (página "Verificación de seguridad", HTTP 403). Hay que leer el anuncio desde mi navegador, con Claude in Chrome y mi sesión, de uno en uno. Nada de descargas masivas ni de saltarse la verificación.
- Alternativa: yo guardo la página (HTML completo) o hago capturas y el sistema las procesa.
- Datos: precio, m² construidos, habitaciones, baños, planta, exterior/interior, ascensor, año, estado, calefacción (central o individual), aire acondicionado, trastero, garaje, certificado energético (consumo y emisiones), descripción, anunciante, referencia, fecha y cambios de precio.
- Campos manuales que añado yo tras la visita: comunidad €/mes (y si incluye calefacción), número del portal, ruido, derramas, ITE/IEE, notas.
- Descargar las fotos y el plano a la carpeta del piso.

## 2. Catastro (API pública, sin clave)
- Datos del inmueble por dirección:
  `https://ovc.catastro.meh.es/ovcservweb/OVCSWLocalizacionRC/OVCCallejero.asmx/Consulta_DNPLOC?Provincia=MADRID&Municipio=MADRID&Sigla=CL&Calle=<CALLE>&Numero=<N>&Bloque=&Escalera=&Planta=<PP>&Puerta=<P>`
  Devuelve referencia catastral, año, superficie total (vivienda + elementos comunes) y cuota de participación. Sin planta ni puerta lista todas las viviendas del portal.
- Superficie y año de una vivienda: `Consulta_DNPRC?Provincia=&Municipio=&RC=<RC20>`.
- Coordenadas: `OVCCoordenadas.asmx/Consulta_CPMRC?Provincia=&Municipio=&SRS=EPSG:4326&RC=<RC14>`.
- Huella del edificio y nº de plantas por parte (EPSG:25830):
  `https://ovc.catastro.meh.es/INSPIRE/wfsBU.aspx?service=wfs&version=2&request=getfeature&STOREDQUERIE_ID=GetBuildingPartByParcel&refcat=<RC14>&srsname=EPSG::25830`
- Si el anuncio no da el número, buscar por la calle y la planta y quedarse con las viviendas cuya superficie encaje (así se identificó Batalla del Salado 37, 3ºA o 3ºC).

## 3. Orientación y sol
- Edificios vecinos con alturas: OpenStreetMap vía Overpass (`way(around:120,lat,lon)[building]`, `building:levels` × 3 m).
- Para cada ventana: punto en la fachada, a la altura de la planta × 3 m + 1,4 m. Cada 5 minutos, el día 21 de cada mes y en hora oficial: hay sol si el sol está delante de la fachada (coseno > 0,08), a más de 1° de altura, y no lo tapan el propio edificio ni los vecinos (intersección rayo-prisma). Posición del sol con las fórmulas NOAA.
- Para saber a qué fachada da cada ventana, encajar el plano sobre la huella del Catastro comparando longitudes de fachada y quiebros.
- Salida: horas de sol al día por ventana y mes, primera y última hora, y orientación de cada fachada en grados.

## 4. Plano editable
- Si el plano es un PDF vectorial: extraer los muros con PyMuPDF (rellenos grises = muros, trazos = puertas y ventanas) y calibrar la escala con una cota conocida. Sale exacto.
- Si es una imagen (lo habitual): detectar muros semiautomáticamente, calibrar con 2-3 cotas del plano y dejar la imagen original de fondo, activable. Hay que revisarlo a mano.
- El editor ya existe (HTML de una página, ver `editor_base.html`): derribar tabiques, muros nuevos, puertas, estancias con m², biblioteca de muebles a escala, medir, deshacer, varias propuestas por piso, copiar en JSON o SVG y capa de sol. Hay que hacerlo genérico: que cargue un JSON por piso (muros, estancias, ventanas, sol, fondo) en vez de llevar los datos dentro.

## 5. Excel comparativo
- **Hoja "Resumen"**, una fila por piso: enlace, dirección, barrio, precio, m² construidos, m² útiles (del plano), €/m², habitaciones, baños, planta, interior/exterior, año, estado, calefacción, comunidad, certificado, horas de sol (dic / mar / jun), reforma estimada, ITP, gastos, entrada, préstamo, cuota mensual, ingresos necesarios, puntuación.
- **Hoja "Supuestos"** (editable):
  - ITP 6% (Madrid, vivienda usada > 250.000 €).
  - Otros gastos de compra: 3.500 €.
  - Ahorro aportado: 250.000 € (probar 200.000–300.000).
  - Hipoteca fija a 30 años: TIN 2,75% (rango 2,10–3,00%). Variable: Euríbor ~3,3% + diferencial.
  - La cuota no debe superar el 35% de los ingresos.
- **Hoja "Pesos"**: criterios y pesos que decido yo (precio, €/m², sol en invierno, ruido, nº de baños, m² del dormitorio más pequeño, estado o reforma necesaria, gastos fijos) y una puntuación ponderada.
- **Una hoja por piso** con todos los datos, el desglose de la reforma y los enlaces a fotos y plano.
- Fórmulas vivas, no valores pegados.

## Pisos ya analizados (para probar)
| Piso | Precio | m² | €/m² | Notas |
|---|---|---|---|---|
| Jaime el Conquistador (Chopera), 6º ext. | 545.000 € | 86 | 6.337 | Reformado, 1939, 3 hab., 2 baños, aire por conductos, oeste |
| Batalla del Salado 37 (Delicias), 3º ext. (A o C) | 585.000 € | 112 (103 + 9 comunes) | 5.223 | Para reformar, 1971, conserje, calefacción central, ventanas de aluminio antiguas |
| Torres Miranda 2, 8ºD (Acacias), interior | 545.000 € | 110 (99 + 11 comunes) | 4.955 | 1965, fachada al este (95°), sin sol directo en invierno, cocina de 1,71 m, plano PDF vectorial |
| Paseo Sta. Mª de la Cabeza (Acacias), 4º ext. | 549.000 € | 114 | 4.816 | 1957, reformado, 1 baño, salón de 29 m², comunidad ~120 € con calefacción (sin repartidores de consumo) |

Precio de referencia en noviembre de 2026 (informe de Idealista): Arganzuela 6.373 €/m², Chopera 5.774, Acacias 6.305, Delicias 6.335, Legazpi 6.781.

## Contexto
- Somos una familia de 4; necesitamos 3 dormitorios y mejor 2 baños.
- Soy autónomo: el banco pedirá 2-3 años de declaraciones.
- Ruido: me importa mucho, trabajo en sonido.
