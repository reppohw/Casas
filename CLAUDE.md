# Sistema de pisos (Madrid) — instrucciones para Claude

Este repositorio analiza y compara pisos en venta. El usuario te pasa un anuncio (enlace de
Idealista, página guardada, capturas o texto pegado) y tú haces el trabajo con el comando
`./pisos`. Lee `README.md` para el detalle de cada orden. Habla en español.

Versión actual: **v1** (anuncio, Catastro, Excel y editor de planos).
**v2 (pendiente):** sol por ventana (OSM + NOAA), extracción automática de muros del PDF o de
la imagen, encaje del plano en la huella del Catastro. No las implementes sin que te lo pidan.

## Desde cualquier dispositivo (móvil, otros ordenadores, la nube)

GitHub es la copia buena y el enlace del informe es lo que el usuario mira:
- **Informe publicado:** artefacto «Comparativa de pisos», slug `fad8522d-6d76-4f42-ac0a-5d62c709a2e3`
  (https://claude.ai/artifact/XyaHHxoF1hFkNVTGqBq19t). Republícalo siempre ahí, nunca crees otro.
- **Al empezar:** `git pull` de la rama `claude/determined-feynman-dd6hh6` (otro dispositivo puede
  haber añadido pisos).
- **Al terminar cualquier cambio:** `python3 -m pytest -q`, commit y push a esa rama, y republica
  `informe.html` en el artefacto de arriba (publish_files con slug y base_version). Dile al usuario
  que recargue el enlace.
- **Sin Claude in Chrome** (sesión en la nube, móvil): no intentes abrir Idealista. Pide capturas
  o el texto copiado del anuncio, transcríbelo a `entrada/<…>/texto.txt` y sigue el flujo desde el
  paso 2 con `--url`. Las fotos de las capturas sirven de plano (`--plano ruta.png`).

## Flujo «analiza <url>»

1. **Leer el anuncio, de uno en uno, con Claude in Chrome y la sesión del usuario.**
   - Abre la URL en una pestaña nueva. Si sale «Verificación de seguridad» o un captcha,
     **para y pide al usuario que la resuelva** en su navegador. Nunca intentes saltarla, ni
     descargues el anuncio con curl/Python, ni abras varios anuncios seguidos.
   - Guarda el texto de la página (`get_page_text`) en `entrada/<AAAA-MM-DD>-<ref>/texto.txt`.
   - Saca las URLs de las fotos con JavaScript en la página y guárdalas, una por línea, en
     `entrada/<…>/fotos_urls.txt`. Las fotos grandes están en el JSON de la galería
     (`adMultimediasInfo`) o en `img[src*="idealista.com"]`; quédate con las de mayor tamaño.
   - Si el usuario te da la página guardada (.html) o capturas, úsalas en su lugar. Con
     capturas o texto pegado: transcribe tú los datos a `texto.txt` con el mismo formato que
     el anuncio («545.000 €», «86 m² construidos», «Planta 6ª exterior», «Construido en 1939»…).
2. **Crear el piso:** `./pisos analiza entrada/<…> --url <url>`
   (crea `datos/<id>/`, extrae datos, descarga fotos, consulta el Catastro y regenera el Excel).
   Si no hay fotos descargadas: `./pisos anuncio <id> --fotos-urls entrada/<…>/fotos_urls.txt`.
3. **Revisar lo extraído** contra la página: abre `datos/<id>/piso.json` y corrige lo que falte
   o esté mal con `./pisos pon <id> anuncio.banos=2 anuncio.calefaccion="central" …`.
   El extractor es por patrones de texto; si Idealista cambia el diseño, confía en lo que ves.
4. **Plano:** mira las fotos (`datos/<id>/fotos/`) y localiza el plano. Márcalo con
   `./pisos anuncio <id> --plano <n>` (o `--plano ruta/plano.pdf`).
5. **Catastro:** si el anuncio no da el número del portal, NO lo inventes. Pregunta al usuario
   o, si el mapa del anuncio deja claro el tramo de calle, prueba un rango:
   `./pisos catastro <id> --numeros 31-45` (se queda con las viviendas cuya superficie encaja).
   Si quedan varios candidatos, díselo (como Batalla del Salado 37, 3ºA o 3ºC).
   Si la calle no aparece, el error sugiere nombres del Catastro: repite con `--calle` y `--sigla`.
6. **Resumen para el usuario:** precio, €/m² frente al barrio, lo que falta
   (`./pisos lista`), lo dudoso, y recuérdale los datos manuales de la visita
   (comunidad, ruido 1-5, derramas, ITE) y que puede calcar el plano con `./pisos plano <id>`.
7. **Guardar y publicar:** commit + push y republicar el informe (ver «Desde cualquier dispositivo»).

## Reglas

- Un piso por comando y por carpeta (`datos/<id>/`). No borres datos de pisos sin permiso.
- Los datos manuales se cambian con `./pisos pon` o en el Excel (celdas amarillas): al
  regenerar, los cambios hechos en el Excel se copian a los JSON antes de reescribirlo.
- El Excel usa fórmulas vivas: no pegues valores calculados en él.
- No subas datos personales del usuario a servicios externos. Las consultas al Catastro son
  públicas y sin clave; espacia las peticiones (ya lo hace el código).
- Antes de dar por buena una entrega: `python3 -m pytest -q`.
