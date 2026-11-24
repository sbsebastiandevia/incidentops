# Bitácora de Ingeniería de Prompts y Contexto — Semana 1 (`CONTEXT_LOG.md`)

**Estudiante(s)**: Sebastian Morales  
**Fecha**: 2026-11-17  
**Modelos / Asistentes Utilizados**: Kiro (asistente de IA integrado al editor).

---

## 1. De Prompts Pobres a Técnicas Clásicas de *Prompt Engineering* (Reto 1: `src/triage_rules.py`)

### 1.1 Diagnóstico de un Prompt Pobre y Ambiguo
> *"El archivo `triage_rules.py` funciona mal con algunos tickets del JSON. Agrégale el equipo recomendado y una clave para duplicados, y no pongas P0 cuando no sea urgente."*

1. **Ambigüedad de valores válidos.** "Equipo recomendado" no enumera los equipos permitidos (`Backend-Core`, `Platform-SRE`, `Data-DBA`, `Security-IAM`) y "clave para duplicados" no define formato. El modelo inventaría nombres y formatos que luego no se pueden comparar. Se corrige enumerando los valores y fijando `<component>:<symptom_category>`.
2. **Restricción negativa y difusa.** "No pongas P0 cuando no sea urgente" define la regla por negación y usa "urgente", un criterio subjetivo. Es el mismo error del código original (la palabra "hoy" disparaba P0): se confunde la urgencia percibida por quien reporta con la gravedad técnica. Se corrige con una instrucción afirmativa basada en impacto: "P0 solo si hay caída global de un servicio crítico o una fuga de datos activa".
3. **Ausencia de contexto y justificación de dominio.** No explica qué significan P0 a P3, ni por qué una fuga entre empresas (INC-1007) debe ser crítica aunque nadie escriba "urgente". Sin el porqué, el modelo no generaliza a casos nuevos.
4. **Falta de ejemplos canónicos.** Sin casos de entrada y salida, "duplicado" queda sin definir (¿mismo texto?, ¿mismo síntoma?). INC-1001 e INC-1006 tienen redacción distinta y son el mismo problema.
5. **Alcance y verificación no definidos.** No dice qué archivos modificar (también hay que tocar `models.py`) ni cómo comprobar el resultado. Se corrige con un criterio de éxito ejecutable: `python -m src.triage_rules` con los 10 casos correctos.
6. **Sin contexto de código.** "Funciona mal con algunos tickets" no identifica cuáles ni cómo. Se corrige adjuntando el bloque `<lsp_context>` y nombrando INC-1002, INC-1007 e INC-1009.

### 1.2 *Chain-of-Thought*, *Self-Consistency* y *Few-Shot Prompting*

**Análisis paso a paso (Chain-of-Thought) de los casos ambiguos** y decisión adoptada:

| Caso | Razonamiento (alcance → riesgo → agrupación) | Decisión |
| :--- | :--- | :--- |
| INC-1002 | Una sola cuenta bloqueada tras 3 intentos. "Hoy mismo" expresa la urgencia del usuario, no un fallo del sistema. Hay vía de recuperación (desbloqueo). | **P2**, `auth-identity`, Security-IAM |
| INC-1007 | Cambiar `company_id` en la URL expone facturas de otra organización: control de acceso roto (IDOR) con datos financieros de terceros. Impacto legal y de confianza. El texto no dice "urgente". | **P0**, `security-access-control`, Security-IAM |
| INC-1009 | La exportación tarda ~20 s pero termina y entrega el archivo completo. "Hoy tenemos cierre" es presión de negocio, no caída. | **P2**, `reporting-api`, Backend-Core |
| INC-1001 / INC-1006 | Mismo componente (pasarela de pagos) y mismo síntoma (HTTP 502), redacciones distintas. | Misma clave `payments-gateway:http-502` |
| INC-1003 / INC-1008 | Mismo componente (`reporting-api`) y mismo síntoma (lentitud > 3 s con > 10 000 registros). | Misma clave `reporting-api:slow-response` |

**Decisión de diseño derivada.** INC-1009 también es lentitud en `reporting-api`, pero el taller no lo cuenta como duplicado de INC-1003/1008. Se separa con otra categoría de síntoma (`slow-export`), porque la causa (exportación) es distinta de la carga de listados.

**Consistencia.** El resultado se comprobó de forma determinista: el motor se ejecuta sobre los 10 incidentes y se compara con una tabla `EXPECTED` dentro del propio módulo (10/10 correctos).

**Prompt estructurado (Rol + `<domain_rules>` con el porqué + Few-Shot + `<task>`):**

```xml
<role>
Eres un ingeniero SRE senior que diseña motores de triaje deterministas en Python.
</role>

<context>
<!-- Salida de: python -m src.context_audit --symbol classify_incident_report -->
<lsp_context> ...definición de classify_incident_report + TriageResult... </lsp_context>
Problema actual: INC-1002 e INC-1009 salen P0 solo por contener "hoy"; INC-1007
(fuga de facturas entre empresas) sale P3.
</context>

<domain_rules>
- P0: caída total de un servicio crítico o brecha de datos activa. Porqué: el negocio
  no puede operar o hay exposición legal inmediata.
- P1: degradación grave con riesgo de caída (p. ej. pool de conexiones al 94 %).
- P2: degradación o impacto acotado a un usuario, con salida correcta o vía de recuperación.
- P3: solicitudes cosméticas o tareas programables (certificado de staging a 14 días).
- La urgencia que expresa quien reporta ("urgente", "hoy") NO determina la severidad:
  la determina el impacto técnico y de negocio.
- Equipos válidos: Backend-Core (aplicación y APIs), Platform-SRE (infraestructura y
  certificados), Data-DBA (bases de datos), Security-IAM (identidad y control de acceso).
- duplicate_group_key = "<component>:<symptom_category>", en minúsculas y con guiones.
</domain_rules>

<examples>
<example>
  entrada: "El gateway de pagos devuelve HTTP 502 en todas las transacciones con tarjeta"
  salida: P0 | payments-gateway | Backend-Core | payments-gateway:http-502
</example>
<example>
  entrada: "Otra vez cayó la pasarela de cobros, a los clientes les sale error 502"
  salida: P0 | payments-gateway | Backend-Core | payments-gateway:http-502   (duplicado del anterior)
</example>
</examples>

<task>
Refactoriza src/triage_rules.py y src/models.py para que TriageResult incluya
recommended_team y duplicate_group_key. Usa una tabla de reglas ordenadas que combine
señales; no uses palabras sueltas. Razona primero en <analysis> y luego entrega el código.
Criterio de éxito: `python -m src.triage_rules` clasifica correctamente los 10 incidentes.
</task>
```

**Resultado verificado** (`python -m src.triage_rules`): 10/10 incidentes correctos; grupos de duplicados detectados `payments-gateway:http-502 → INC-1001, INC-1006` y `reporting-api:slow-response → INC-1003, INC-1008`.

---

## 2. Flujo Explorar → Destilar → Ejecutar (Reto 2: SLA en Horario Hábil y ADR-002)

### 2.1 Exploración de Diseño y Destilación
- **Objetivo explorado**: cálculo de SLA en horario hábil (P2/P3, lunes a viernes 08:00–18:00) frente a 24/7 (P0/P1) y escalamiento al 75 %.
- **Casos borde identificados**: creación en sábado; creación el viernes a las 18:30 (fuera de ventana); evaluación el lunes a las 08:30; cruce de dos fines de semana; umbral exacto del 75 % (360 min) y su vecino (359); incidente vencido; incidente resuelto.
- **Hallazgo adicional**: `requires_escalation` incluía `not is_breached`, así que se apagaba al vencer el SLA, el momento en que más se necesita escalar.
- **Resumen destilado (10 líneas)**:
  > 1. P0/P1 cuentan calendario continuo; P2/P3 solo L–V 08:00–18:00 (máx. 600 min/día).
  > 2. Descartado: iterar minuto a minuto (O(minutos), desperdicio).
  > 3. Descartado: fórmula cerrada por semanas (muchos casos borde en los extremos, difícil de auditar).
  > 4. Decidido: recorrer día a día sumando la intersección de [creación, fin] con la ventana hábil; O(D), sin librerías.
  > 5. Sábados, domingos y horas fuera de ventana aportan 0.
  > 6. Fechas ingenuas en hora local; sin festivos ni zonas horarias (fuera de alcance).
  > 7. Escalamiento = sin resolver Y elapsed ≥ 75 % del SLA; incluye los incumplidos.
  > 8. Un incidente resuelto nunca escala.
  > 9. `remaining_minutes` puede ser negativo (indica el exceso).
  > 10. Verificación: 9 casos con minutos y banderas esperados, ejecutables por terminal.

### 2.2 Ejecución con Contexto Curado (*Context Engineering*)
Prompt estructurado con el que se generó el **ADR (`docs/adr/002-calculo-sla-horario-habil.md`)** y la refactorización de `src/sla_calculator.py`:

```xml
<context>
<!-- python -m src.context_audit --symbol evaluate_sla_status -->
<lsp_context> ...evaluate_sla_status + SLARule + Incident + SLAEvaluation + SLA_POLICY_TABLE... </lsp_context>
<adr_template> contenido de docs/adr/000-template.md </adr_template>
</context>

<decision_summary>
(las 10 líneas destiladas de la sección 2.1)
</decision_summary>

<constraints>
- Función pura y determinista; sin dependencias externas.
- Complejidad O(D), D = días entre creación y evaluación.
- Mantener la firma pública de evaluate_sla_status y los campos de SLAEvaluation.
</constraints>

<task>
1) Redacta docs/adr/002-calculo-sla-horario-habil.md con la plantilla, incluyendo un
   diagrama Mermaid (flowchart TD) del cálculo y de la transición a escalamiento.
2) Refactoriza src/sla_calculator.py según el ADR y deja en __main__ al menos 5 casos
   borde que verifiquen los minutos esperados.
</task>
```

**Resultado verificado** (`python -m src.sla_calculator`): 9/9 casos correctos. Ejemplo de referencia: P2 creado viernes 17:00 y evaluado lunes 09:00 pasó de **3 840 min** (error) a **120 min** (correcto).

---

## 3. Tipos de Modelos y Matriz de Decisión Arquitectónica

### 3.1 Comparación de Tipos de Modelos
1. **Modelo rápido / estándar (ej. Flash, Mini, Haiku o modo estándar)**:
2. **Modelo de razonamiento extendido (*Thinking Model*)**:
- ¿En cuál de las tareas de la semana fue indispensable el modelo de razonamiento y en cuál bastó el modelo rápido?

### 3.2 Matriz de Decisión Arquitectónica

| Escenario / Requerimiento | Paradigma Elegido | Justificación Técnica (Determinismo, Costo, Latencia, Riesgo de Alucinación) |
| :--- | :--- | :--- |
| 1. Contabilizar minutos hábiles y verificar si un ticket superó el 75 % de su SLA | **Código determinista** | Es una regla exacta con resultado único y auditable. Costo y latencia nulos. Un modelo generativo podría errar la aritmética de fechas; aquí un error significa multas o incumplimientos mal reportados. |
| 2. Explorar casos borde y redactar un ADR antes de modificar la arquitectura de consultas SQL | **Asistente GenAI en chat** | Tarea abierta donde se necesita razonar y generar texto. Un humano revisa el resultado antes de tocar producción, así que el riesgo de alucinación queda contenido. No requiere latencia baja ni ejecutarse en tiempo de ejecución. |
| 3. Detectar anomalías numéricas en millones de métricas de CPU/RAM por minuto | **ML clásico** (p. ej. modelos estadísticos o Isolation Forest sobre series) | Volumen alto y baja latencia. Un LLM sería lento, caro por token y poco fiable con números. El ML clásico es barato por inferencia y se evalúa con métricas reproducibles. |
| 4. Clasificar reportes en lenguaje natural abierto cuando las reglas deterministas no cubren nuevos patrones | **LLM en tiempo de ejecución con barandas** | El lenguaje abierto supera las reglas fijas. Mitigación del riesgo: salida estructurada validada, *fallback* a las reglas deterministas, `consistency_ratio` (Self-Consistency) y revisión humana cuando la confianza es baja. Se acepta mayor costo y latencia. |

---

## 4. Economía de Tokens y Curaduría de Contexto con `tiktoken` (LSP vs. `grep`/`read` vs. `glob`/`read`)

### 4.1 Medición Empírica en *IncidentOps*

| Estrategia de Recolección de Contexto | Alcance (Archivos / Nodos) | Caracteres Totales | Tokens (`tiktoken o200k_base`) | % de Reducción vs. Fuerza Bruta |
| :--- | :--- | :---: | :---: | :---: |
| **1. Fuerza Bruta (`glob` + `read` todo)** | Todos los archivos del proyecto | | | 0% (Línea base) |
| **2. Búsqueda Textual (`grep` + `read` `.py`)** | Archivos `.py` donde aparece el símbolo | | | |
| **3. Semántica vía LSP (`definition` + `references` + `hover`)** | Solo definición, tipos asociados y líneas de invocación | | | |

### 4.2 Comparación de Formatos de Serialización (`--compare-formats`)

| Formato | Caracteres | Tokens |
| :--- | :---: | :---: |
| JSON indentado | | |
| JSON compacto | | |
| YAML | | |
| CSV | | |
