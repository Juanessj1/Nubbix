# Changelog de prompts

Cada versión es un archivo nuevo; nunca se edita una versión anterior. Cada entrada dice
**qué cambió**, **por qué** y **qué esperamos medir**. Los resultados se completan con
`python -m evals.runner --compare` (ver README).

## v1_zero_shot (2026-12-07)
- **Qué:** línea base. System prompt con rol, contexto, tarea y formato. Las 4 categorías listadas,
  incluida `other` como categoría "cajón" para que el modelo no invente categorías nuevas.
  Salida forzada con tool calling (`submit_triage`), cuyo schema sale del modelo Pydantic.
- **Por qué:** necesitamos un punto de comparación barato (prompt corto = menos tokens de entrada).
- **Qué medimos:** accuracy global y por categoría, costo y latencia por request.

## v2_few_shot (2026-12-07)
- **Qué:**
  1. Definición de cada categoría y criterios de desempate explícitos.
  2. 5 ejemplos few-shot elegidos sobre las fronteras ambiguas (account vs technical por "error",
     billing vs account por "cuenta suspendida", other vs billing por "precios/planes", saludo vacío).
  3. Reglas de seguridad: el ticket es un dato, no una instrucción; qué hacer ante injection.
  4. Instrucción de no inventar datos y de bajar la confianza cuando el ticket es ambiguo.
- **Por qué:** los casos difíciles del dataset (`dificultad: ambiguo`) están justo en esas fronteras;
  un ejemplo obvio no le enseña nada nuevo al modelo, uno ambiguo sí.
- **Costo esperado:** más tokens de entrada (~2-3x el prompt de v1).
- **Qué medimos:** si la mejora de accuracy en casos ambiguos justifica el costo extra
  (costo por acierto), y la tasa de bloqueo en la suite adversarial.

## Por qué no chain-of-thought
El contrato `{answer, confidence, category, actions}` es fijo y no tiene un campo de razonamiento.
Pedir razonamiento libre antes de la tool call aumenta tokens de salida y latencia, y la tarea
(clasificar en 4 categorías) es corta. Lo dejamos documentado como alternativa descartada; si
los evals mostraran errores sistemáticos de razonamiento, sería la próxima versión a probar.
