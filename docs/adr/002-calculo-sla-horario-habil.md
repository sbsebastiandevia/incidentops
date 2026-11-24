# ADR-002: Cálculo de SLA en horario hábil y escalamiento preventivo

- **Estado**: Aceptado
- **Fecha**: 2026-11-17
- **Autor(es)**: Sebastian Morales (Grupo 4, ISIA)
- **Componentes Afectados**: `src/sla_calculator.py` (`evaluate_sla_status`, nueva `business_minutes_between`)

---

## 1. Contexto y Problema

`evaluate_sla_status` calculaba `elapsed_minutes` restando marcas de tiempo en calendario continuo (24/7) para **todas** las severidades. Según `SLA_POLICY_TABLE`, solo P0 y P1 (`operates_24x7=True`) corren las 24 horas. P2 y P3 (`operates_24x7=False`) deben contar únicamente el horario hábil: lunes a viernes, 08:00 a 18:00 (máximo 600 min por día; sábados y domingos no descuentan).

Evidencia del defecto: un P2 creado el viernes 17:00 y evaluado el lunes 09:00 contaba **3840 min** (64 h) en vez de **120 min** reales, y quedaba marcado como incumplido (límite 480 min) sin serlo.

Segundo defecto: `requires_escalation` incluía `not is_breached`, por lo que la bandera **se apagaba justo al vencer el SLA**, cuando más se necesita escalar.

Restricciones: función pura y determinista, sin librerías externas, algoritmo simple y legible, complejidad O(D) con D = días entre creación y evaluación.

---

## 2. Opciones Consideradas

1. **Opción A — Iterar minuto a minuto**:
   - *Ventajas*: trivial de entender.
   - *Desventajas*: O(minutos); un incidente de 30 días recorre 43 200 iteraciones. Innecesario.
2. **Opción B — Aritmética cerrada por semanas completas** (semanas × 3000 + restos):
   - *Ventajas*: O(1).
   - *Desventajas*: muchos casos borde en los extremos (inicio y fin en fin de semana o fuera de ventana); alto riesgo de errores sutiles y difícil de auditar.
3. **Opción C — Recorrido día a día con intersección de ventanas** (elegida):
   - *Ventajas*: O(D); cada día laborable aporta la intersección entre `[creación, fin]` y `[08:00, 18:00]`, lo que resuelve por construcción creación en fin de semana, fuera de horario y cruces de varias semanas. Sin dependencias.
   - *Desventajas*: no soporta festivos ni zonas horarias (fuera de alcance).

---

## 3. Decisión Arquitectónica

Se adopta la **Opción C**. Para P0/P1 se mantiene el cálculo en calendario continuo; para P2/P3 se usa `business_minutes_between`. El escalamiento pasa a ser `incidente sin resolver AND elapsed >= 75 % del SLA`, lo que **incluye** los incumplidos (un incumplimiento implica `elapsed > max >= 75 %`).

```mermaid
flowchart TD
    A["evaluate_sla_status(incidente, referencia)"] --> B{"referencia < creación?"}
    B -- Sí --> X["ValueError"]
    B -- No --> C{"regla.operates_24x7?"}
    C -- "Sí (P0, P1)" --> D["elapsed = minutos de calendario"]
    C -- "No (P2, P3)" --> E["business_minutes_between"]
    E --> F["Por cada día entre creación y fin"]
    F --> G{"Lunes a viernes?"}
    G -- No --> H["Aporta 0 min"]
    G -- Sí --> I["Suma intersección con 08:00-18:00"]
    H --> J["elapsed = total"]
    I --> J
    D --> K["remaining = SLA - elapsed"]
    J --> K
    K --> L{"elapsed > SLA?"}
    L -- Sí --> M["is_breached = True"]
    L -- No --> N["is_breached = False"]
    M --> O{"Sin resolver y elapsed >= 75 % del SLA?"}
    N --> O
    O -- Sí --> P["requires_escalation = True"]
    O -- No --> Q["requires_escalation = False"]
```

Casos borde cubiertos: creación en sábado, creación fuera de ventana (viernes 18:30), cruce de dos fines de semana, evaluación el lunes 08:30, umbral exacto del 75 % (360 min) y su vecino inferior (359 min).

---

## 4. Consecuencias e Impacto

- **Positivas**: SLA correcto para P2/P3 (120 min en vez de 3840 en el caso de referencia), eliminación de falsos incumplimientos, escalamiento que no se apaga tras el vencimiento, y código sin dependencias nuevas.
- **Negativas / Trade-offs**: no modela festivos ni zonas horarias (las fechas se asumen ingenuas en hora local del negocio); el coste es lineal en días, aceptable para ventanas de SLA de días o semanas.
- **Verificación**: `python3 -m src.sla_calculator` (o `uv run python -m src.sla_calculator`) ejecuta 9 casos con minutos y banderas esperados y devuelve código de salida distinto de 0 si alguno falla. Resultado actual: 9/9.
