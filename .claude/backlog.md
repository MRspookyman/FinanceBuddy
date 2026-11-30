# Backlog de FinanceBuddy

La memoria de los agentes de revisión: **lo vivo** (pendiente, en curso y sin comprobar). Lo cerrado (hecho y descartado) está en
`.claude/backlog-archivo.md`, que **no se lee entero**: se busca. Los informes con fecha de `.claude/informes/` son material de
trabajo y no se guardan en git; esto sí.

Con `python .claude\herramientas\backlog.py` (sin gastar tokens): `resumen` (lo vivo en una línea cada cosa), `buscar <palabras>`
(en los dos archivos, antes de proponer algo), `ronda` (la siguiente ronda solo con el backlog), `siguiente` (próximo id),
`en-curso B-123`, `hecha B-123 "nota"`, `descartar B-123 "motivo"` (las dos últimas la pasan al archivo) y `comprobar`.

## Cómo se usa
- **Estado**: `pendiente` (aceptada, sin hacer) · `en curso` (alguien la tiene a medias: decir qué falta) · `hecha` (el revisor dio
  el visto bueno) · `descartada` (con el motivo) · `sin comprobar` (venía de antes y nadie ha mirado si está hecha).
- **Tipo**: `fallo` · `cifra` · `accesibilidad` · `mejorar` · `quitar` · `añadir`.
- **Riesgo**: `directa` o `con permiso` (cambia el formato de los datos, borra o transforma datos, internet o dependencia nueva,
  seguridad del servidor, cambia lo que significa una cifra, quita algo que existe). Lo decide `fb-filtro`.
- El filtro añade entradas (`pendiente` o `descartada`). El orquestador pasa a `en curso` al encargar y a `hecha` cuando el
  revisor dice «pasa». Nadie borra entradas: lo descartado se queda, para que no vuelva.
- Lo que el usuario comente al usar la app entra como entrada nueva con origen `usuario`, y va delante de todo.
- Identificadores correlativos (`B-001`…); no se reutilizan.

## Pendiente

| Id | Qué | Tipo | Riesgo | Esfuerzo | Origen · nota |
|---|---|---|---|---|---|
| B-020 | Rendimiento de `App.datos()` con mucho historial | mejorar | directa | alto | código 09/10 · hay que medirlo con datos reales |

## Sin comprobar (venían de antes; mirar si están hechas antes de encargarlas)

| Id | Qué | Tipo | Origen |
|---|---|---|---|
