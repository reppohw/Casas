# Sistema de pisos · v1

Analiza anuncios de pisos en Madrid y los compara en un Excel. Tú le pasas un anuncio (en Claude
Code: `analiza <url>`) y el sistema:

1. **Extrae los datos del anuncio** (precio, m², habitaciones, baños, planta, exterior, ascensor,
   año, estado, calefacción, aire, trastero, garaje, certificado energético, descripción,
   anunciante, referencia, fecha y bajadas de precio), las **fotos** y el **plano**.
2. **Busca el inmueble en el Catastro** (referencia catastral, superficie de la vivienda y de
   comunes, cuota, año, coordenadas y plantas del edificio). Si no hay número de portal o puerta,
   prueba los portales que le digas y se queda con la vivienda cuya superficie encaja.
3. **Añade el piso al Excel comparativo** (`comparativo.xlsx`) con fórmulas vivas.
4. **Plano editable**: un editor en el navegador para calcar el plano del anuncio a escala y probar
   distribuciones (derribar tabiques, muros, puertas, muebles, varias propuestas).

En la **v2** llegarán el cálculo de sol por ventana y la extracción automática de muros del plano.

## Instalar (Mac, una vez)

```bash
cd ~/Downloads && unzip Sistema_pisos_v1.zip -d ~/Pisos
```

```bash
cd ~/Pisos/Sistema_pisos_v1
```

```bash
python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
```

Comprobar que todo va bien:

```bash
.venv/bin/python -m pytest -q
```

```bash
./pisos lista
```

## Uso diario

### Con Claude Code (lo normal)

Abre Claude Code en la carpeta del sistema y escribe:

```
/analiza https://www.idealista.com/inmueble/12345678/
```

Claude abre el anuncio en tu Chrome (con tu sesión, de uno en uno; si sale la verificación de
seguridad te pedirá que la pases tú), guarda el texto y las fotos, crea el piso, consulta el
Catastro, regenera el Excel y te resume lo que falta. También vale pasarle la página guardada,
capturas o el texto pegado. Las instrucciones que sigue están en `CLAUDE.md`.

### A mano

Guarda el anuncio desde el navegador (**Archivo › Guardar como › Página web completa**) y:

```bash
./pisos analiza ~/Downloads/anuncio.html --url "https://www.idealista.com/inmueble/12345678/"
```

| Orden | Qué hace |
|---|---|
| `./pisos analiza <página.html \| texto.txt \| carpeta>` | Todo de una vez: crea el piso, datos, fotos, Catastro y Excel |
| `./pisos anuncio <piso> --plano 7` | Marca la foto 7 como plano (o `--plano plano.pdf`) |
| `./pisos anuncio <piso> --fotos-urls urls.txt` | Descarga las fotos de una lista de URLs |
| `./pisos catastro <piso> --numero 37 --puerta A` | Consulta directa al Catastro |
| `./pisos catastro <piso> --numeros 31-45` | Sin número: busca en esos portales por superficie |
| `./pisos pon <piso> ruido=4 comunidad_mes=120` | Datos manuales (o `anuncio.banos=2` para corregir el anuncio) |
| `./pisos plano [<piso>]` | Abre el editor de planos en el navegador |
| `./pisos excel` | Regenera `comparativo.xlsx` |
| `./pisos lista` | Pisos y lo que le falta a cada uno |

`<piso>` puede ser el id completo o un trozo único: `./pisos plano torres`.

Datos manuales tras la visita (`./pisos pon` o celdas amarillas del Excel): `comunidad_mes`,
`comunidad_incluye_calefaccion`, `ibi_anual`, `portal`, `ruido` (1 muy ruidoso – 5 silencioso),
`derramas`, `ite_iee`, `sol_dic` / `sol_mar` / `sol_jun` (hasta que llegue la v2) y `notas`.

## El Excel

- **Resumen**: una fila por piso con precio, m² (construidos y útiles del plano), €/m² y diferencia
  con el precio medio del barrio, habitaciones, baños, planta, año, estado, calefacción,
  comunidad, certificado, horas de sol, reforma estimada, ITP, gastos, préstamo, entrada,
  cuota, ingresos necesarios y **puntuación**. Pulsa el nombre del piso para ir a su hoja.
- **Supuestos**: ITP 6%, gastos 3.500 €, ahorro 250.000 €, financiación 80%, hipoteca fija a
  30 años al 2,75% (o variable: Euríbor + diferencial), cuota máxima 35% de los ingresos,
  precios de reforma y €/m² por barrio. Cambia una celda y se recalcula todo.
- **Pesos**: tus criterios (precio, €/m², sol en invierno, ruido, baños, dormitorio más pequeño,
  reforma, gastos fijos) y su peso. Cada criterio puntúa de 0 a 10 entre los pisos de la lista.
- **Una hoja por piso**: todos los datos, Catastro, datos manuales, desglose de la reforma
  (editable), enlaces a fotos y plano, y una tabla de cuota según ahorro y tipo de interés.

Puedes editar el Excel: al regenerar (`./pisos excel`), lo que hayas cambiado en celdas amarillas,
Supuestos y Pesos se guarda antes en los JSON, así que no se pierde. Cierra el Excel antes de
regenerar.

## El editor de planos

```bash
./pisos plano torres
```

Se abre en el navegador y **guarda solo** en `datos/<piso>/plano.json` (y deja la versión anterior
en `plano.anterior.json`). Tiene dos modos:

**Plano base** (el piso tal como es hoy), para calcar el plano del anuncio:

1. **Calibrar**: pulsa en un extremo de una cota del plano, arrastra hasta el otro y escribe
   cuánto mide (con coma: `3,23`). El fondo queda a escala. Comprueba otra cota con **Medir**.
2. **Muro**: arrastra sobre cada muro. Se ajusta a 5 cm, va en recto (Alt para inclinado) y se
   pega a las esquinas de los muros que ya hay. Elige grosor: tabique 10 cm o fachada 30 cm
   (las fachadas no se pueden derribar en las propuestas).
3. **Ventana**: arrastra sobre la fachada. Se asigna sola a la estancia de al lado.
4. **Estancia**: arrastra un rectángulo y ponle nombre. Llama «Hab.» o «Dormitorio» a los
   dormitorios y «Baño» o «Aseo» a los baños: el Excel cuenta así los m² útiles y el
   dormitorio más pequeño.

Si el piso no tiene plano de fondo, arrastra la imagen del plano encima del editor.
La pestaña **Fondo** tiene la opacidad, mover, girar 90° y la orientación (hacia dónde mira la
parte de arriba del plano).

**Propuestas**: derribar tabiques, muros nuevos, puertas, estancias con m², biblioteca de
muebles a escala, medir, deshacer, varias propuestas por piso, copiar una propuesta o el SVG.

Atajos: Ctrl+Z deshacer · Supr borrar · R girar · Esc soltar la herramienta · B fondo.

## Carpetas

```
pisos                 lanzador (./pisos …)
pisoslib/             código: anuncio, catastro, excel, servidor del editor, línea de comandos
editor/plano.html     editor de planos (genérico: carga el plano.json de cada piso)
datos/<piso>/         piso.json, plano.json, fotos/, plano/, anuncio/, catastro/
datos/supuestos.json  tus cambios en Supuestos y Pesos
comparativo.xlsx      el Excel (se regenera)
entrada/              páginas guardadas, texto y capturas tal como llegan (opcional)
tests/                pruebas (python -m pytest -q)
```

## Pisos de prueba incluidos

| Piso | Precio | m² | Qué tiene |
|---|---|---|---|
| Jaime el Conquistador, 6º (Chopera) | 545.000 € | 86 | Datos del anuncio; falta el número del portal |
| Batalla del Salado 37, 3º (Delicias) | 585.000 € | 112 | Catastro con dos candidatos (3ºA o 3ºC); reforma integral + ventanas |
| Torres Miranda 2, 8ºD (Acacias) | 545.000 € | 110 | Catastro, plano a escala del PDF, sol por ventana y 4 propuestas |
| Pº Sta. Mª de la Cabeza, 4º (Acacias) | 549.000 € | 114 | Plano calcado sobre la imagen del anuncio; falta el número del portal |

## Versiones

- **v1** (diciembre de 2026): extracción del anuncio, Catastro, Excel comparativo y editor de
  planos genérico con calibración y calco sobre el plano del anuncio.
- **v2** (pendiente): orientación y horas de sol por ventana, muros automáticos desde PDF
  vectorial o imagen, encaje del plano en la huella del Catastro.
