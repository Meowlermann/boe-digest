# Reglas editoriales

Reglas de lo que se publica y de cómo se escribe. No están abiertas a
discusión en cada tarea. Si una PR las cambia, se actualiza este fichero
y [DECISIONES.md](DECISIONES.md) en la misma PR.

El contacto público es contacto@terceracamara.es. En un repositorio
público no se escriben nombres de personas, correos personales, cuentas
ni secretos. Los nombres propios solo salen del boletín oficial y en su
función pública.

## No inventar datos

No se inventa ningún dato, cifra, nombre, fecha ni cita. Solo se usa lo
que aparece en la publicación oficial. No se atribuye a nadie una frase
que no figure literalmente en el documento. Lo que va entre comillas es
literal de la fuente: se puede recortar (con «…» o «[…]») y quitar
acotaciones, pero nunca reescribir.

Si un dato no se puede obtener, se dice. No se rellena ni se estima sin
avisar. Cada pieza enlaza al documento concreto del que sale, no a una
portada.

Cuando una página explica una regla (cómo se vota, cuántos se eligen), la
regla sale del texto consolidado de la ley en el BOE, citado con su URL en
el código y en [DECISIONES.md](DECISIONES.md), no de un informe ni de
memoria. A qué elección se refiere un dato (su fecha) sale de la fuente
cargada, nunca de un texto fijo: si la fuente no la cita, no se pone.

La sátira, si la hay, va en el titular y en el ángulo, nunca en los hechos.

## La misma mordacidad para todo el arco político

La mordacidad se reparte por igual entre todos los grupos políticos.
Ningún día puede quedar como un ataque desproporcionado a un solo
partido. El mismo criterio vale para todo el arco.

## Lenguaje llano

Se escribe en castellano llano, para un lector que no tiene por qué
conocer la jerga del BOE ni de las Cortes. Si hace falta un término
técnico, se explica junto al dato. Se evitan las siglas opacas y los
rótulos que solo entiende quien ya trabaja con el boletín.

## Siglas y nombres de candidaturas, tal como los escribe el BOE

Las siglas y los nombres de partidos, federaciones, coaliciones y
agrupaciones se escriben literalmente como en el BOE (SUMAR, VOX, PP,
PSOE…), con sus mayúsculas, guiones y paréntesis. No hay tabla de nombres
cortos ni de equivalencias: la sigla es la que el BOE pone entre paréntesis
tras el nombre y, si no la pone, se usa el nombre entero.

Única excepción: la comparativa de escaños entre la XV y la XVI Legislatura
usa la lista cerrada de equivalencias de comparativa_xv_xvi.py, comprobada
contra la proclamación de la JEC de 2023 y explicada junto a cada tabla. La regla de
evitar siglas opacas vale para la jerga del boletín, no para el nombre
oficial de una candidatura.

## Publicar solo lo claro

Si una extracción, una clasificación o una frase no está clara, no se
publica como si lo estuviera. En la duda, se omite o se remite a la
fuente oficial. Las herramientas nuevas son deterministas: nada de
modelos ni de APIs de pago.

## Nunca calcular fechas, plazos ni estados en empleo

En empleo no se calculan fechas de cierre, plazos ni estados. El plazo
se muestra en lenguaje llano solo cuando la frase literal del BOE pasa
una regla estricta; si no, se remite a «Consulta el plazo en el BOE».
La fecha de otro diario (autonómico o provincial) solo se cita cuando el
propio BOE la trae completa y sin ambigüedad; no se construye un enlace
ni se infiere el día. El estado de una convocatoria es el que consta,
no el que resultaría de contar días.

## Sin LLM, salvo los titulares de Gemini, con su etiqueta de IA

La única capa con modelo es `redaccion.py` (Gemini), y solo para
titulares y entradillas de piezas que ya tienen texto oficial. Se
publican si pasan la verificación contra la fuente, dentro de la cuota
gratuita o de la suscripción. Van marcados como editoriales (etiqueta
visible y `alternativeHeadline` en el JSON-LD). El resto del sitio —
resúmenes deterministas, archivo histórico, extractores, clasificaciones—
no usa modelos. No se añade un LLM nuevo ni dependencias de pago.

## Evitar tarjetas y criterio de enlaces

No se abusa de tarjetas: cuando una lista o una fila tipográfica basta,
se prefiere eso. Los mockups son solo referencia; en producción solo
entran datos reales.

- **Titulares y navegación:** sin subrayado, siempre que la interacción
  ofrezca una respuesta visual clara (cambio de color, grosor, filete o
  indicador activo).
- **Enlaces dentro de texto corrido:** deben ser inconfundibles (color de
  acento y subrayado limpio en prosa), con un foco de teclado
  (`:focus-visible`) siempre visible y de alto contraste (matiz aprobado
  por el responsable el 01-01-2027).
