---
description: Analiza un anuncio de piso (enlace de Idealista, página guardada, capturas o texto)
argument-hint: <url | ruta a .html | carpeta con capturas>
---

Analiza este anuncio siguiendo el flujo «analiza <url>» de CLAUDE.md: $ARGUMENTS

Pasos: lee el anuncio (con Claude in Chrome y mi sesión si es una URL, de uno en uno y sin
saltarte la verificación de seguridad), guarda texto y URLs de fotos en `entrada/`, ejecuta
`./pisos analiza`, revisa y corrige los datos con `./pisos pon`, marca el plano entre las fotos,
resuelve el Catastro (pregúntame el número del portal si no lo da el anuncio) y termina con un
resumen corto: precio, €/m² frente al barrio, puntuación en el Excel, lo que falta y lo dudoso.
