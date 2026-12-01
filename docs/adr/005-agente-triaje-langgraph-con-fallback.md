# ADR-005: Triaje con agente LangGraph detrás de un puerto, con reglas deterministas como respaldo

- **Estado**: Aceptado
- **Fecha**: 2026-12-01
- **Autor(es)**: Sebastián Morales (Grupo 4, ISIA)
- **Reemplaza a**: parcialmente la restricción de "motor de triaje exclusivamente determinista
  por reglas" de `docs/constitution.md` y del principio I de la Constitución (adoptada con
  `ADR-003`). Las reglas no desaparecen: pasan a ser la línea base y el mecanismo de respaldo
  detrás de un puerto.

---

## 1. Contexto y Problema

El triaje se resuelve con una tabla de reglas que exige palabras concretas
(`src/domain/triage_rules.py`). Es predecible y no depende de nada externo, pero solo entiende
los reportes que usan su vocabulario. Medido sobre los casos del hito:

- Un reporte parafraseado de caída total de cobros ("los usuarios no logran finalizar compras con
  tarjeta en el checkout; toda la facturación está caída") queda como **P3 sin clasificar**,
  porque no dice "502". Es el mismo problema que vimos con INC-3102 en la práctica.
- Una fuga de documentos entre empresas al cambiar `tenant_id` queda como **P3 sin clasificar**:
  la regla de seguridad reconoce `company_id` y "otra empresa", pero no `tenant_id` ni
  "otras empresas". Es un falso negativo de seguridad.
- El falso positivo por la palabra "hoy" se corrigió en la Semana 1 ordenando las reglas por
  impacto, pero la corrección solo cubre las palabras que alguien previó.

Cada sinónimo nuevo exige editar la tabla, y la tabla no puede usar el historial de incidentes
que ya tenemos indexado en pgvector. Al mismo tiempo, el servicio no puede depender de que
Gemini responda: en el plan gratuito hay cuotas, latencia variable y caídas, y el triaje debe
seguir funcionando sin red y sin clave.

La decisión es dónde y cómo incorporar un clasificador basado en LLM sin perder la
disponibilidad determinista ni contaminar el dominio.

---

## 2. Opciones Consideradas

1. **Opción A — Reemplazar `triage_rules.py` dentro de `src/domain/` por una llamada a Gemini**
   (`langchain-google-genai` importado desde el dominio):
   - *Ventajas*: un solo lugar de clasificación y menos piezas; el cambio es pequeño.
   - *Desventajas*: el dominio queda acoplado a un SDK, a la red y a una clave; las pruebas del
     dominio dejan de ser offline y deterministas; sin cuota o sin red no hay triaje; viola la
     frontera de ADR-003 que Ruff vigila (`TID251`).
2. **Opción B — Puerto `TriageClassifierPort` en `src/application/ports.py`**, con
   `RuleBasedTriageClassifier` (las reglas actuales) como implementación determinista y
   `LangGraphTriageAgent` en `src/adapters/outbound/`, que consulta incidentes similares a
   través de `IncidentSemanticSearchPort` y cae a las reglas ante cualquier fallo:
   - *Ventajas*: el dominio sigue puro y probado sin red; REST, CLI y MCP ganan el agente sin
     cambios en su lógica; el respaldo es automático y explícito (`strategy`); se reutiliza el
     índice semántico de la Semana 3; cambiar de modelo o de framework es cambiar un adaptador.
   - *Desventajas*: dos clasificadores que mantener alineados (catálogo de componentes, equipos
     y claves); resultados no deterministas cuando responde el agente; más latencia y costo por
     llamada; hay que validar la salida del modelo contra los literales del dominio.

---

## 3. Decisión Arquitectónica

Se elige la **Opción B**. Es la única que mejora la comprensión de reportes parafraseados sin
convertir la disponibilidad del triaje en una dependencia de un proveedor externo. Las reglas
de `src/domain/` dejan de ser el único clasificador, pero siguen siendo la fuente de los valores
válidos (severidades, equipos, catálogo de claves) y el resultado garantizado cuando el agente no
puede responder.

```mermaid
flowchart LR
    subgraph inbound["Adaptadores primarios"]
        API["REST"]
        CLI["CLI"]
        MCP["MCP"]
    end
    subgraph app["Aplicación"]
        SVC["IncidentService"]
        TPORT["TriageClassifierPort"]
        SPORT["IncidentSemanticSearchPort"]
    end
    subgraph domain["Dominio (puro)"]
        RULES["Reglas de triaje y literales válidos"]
    end
    subgraph outbound["Adaptadores secundarios"]
        AGENT["LangGraphTriageAgent (Gemini)"]
        RB["RuleBasedTriageClassifier"]
        PGV["Índice pgvector"]
    end
    API --> SVC
    CLI --> SVC
    MCP --> SVC
    SVC --> TPORT
    SVC --> RULES
    AGENT -. implementa .-> TPORT
    RB -. implementa .-> TPORT
    AGENT --> SPORT
    AGENT --> RB
    PGV -. implementa .-> SPORT
    RB --> RULES
```

---

## 4. Consecuencias y Trade-offs

- **Positivas**: el triaje entiende reportes con otras palabras y puede apoyarse en el historial;
  el dominio y sus pruebas siguen sin red; todos los canales reciben la misma clasificación y
  saben cuál estrategia la produjo; si Gemini falla, el servicio responde igual que hoy.
- **Negativas / Trade-offs**: la misma entrada puede clasificarse distinto en dos llamadas al
  modelo, así que las pruebas automatizadas usan dobles y la calidad real solo se mide con
  pruebas en vivo; cada triaje con IA cuesta una llamada (o dos, con la búsqueda) y depende de la
  cuota gratuita; el catálogo de componentes y claves debe mantenerse coherente entre las reglas
  y el prompt; una respuesta del modelo con literales inválidos se descarta y cae a las reglas.
