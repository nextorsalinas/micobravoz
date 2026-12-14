# CobraVoz — Cobros QR y Citas por Voz Serverless en AWS (`pey.build`)

> **Un solo micrófono para agendar citas con apartado, generar cobros QR reales de CoDi (vía API de Pey) y escuchar la confirmación del pago al instante** — inclusión financiera diaria para negocios presenciales de servicios sobre una arquitectura 100% serverless con **AWS CDK, API Gateway, Lambda Python y DynamoDB**.

- **App en vivo:** https://ijvd64bzfc.execute-api.us-east-2.amazonaws.com

---

## Arquitectura Serverless en AWS (`us-east-2`)

```mermaid
flowchart LR
    UI["PWA Móvil / Mostrador"] <-->|"WebSocket directo (token efímero v1alpha)"| GEM["Google Gemini Live"]
    UI -->|"REST /api/*"| APIGW["Amazon API Gateway (HTTP API)"]
    APIGW --> L["AWS Lambda (Python 3.12 · FastAPI + Mangum)"]
    L -->|"1. Genera QR CoDi"| PEY["API de Pey (CoDi)"]
    L -->|"2. Persiste cobros y citas"| DDB["Amazon DynamoDB (CobrosTable + CitasTable)"]
    PEY -->|"3. POST /webhooks/pey (Standard Webhooks)"| APIGW
    L -->|"4. Tablero en vivo + Confirmación hablada"| UI
```

---

## Stack Tecnológico

| Capa | Tecnología | Rol en CobraVoz |
|---|---|---|
| **Infraestructura (IaC)** | **AWS CDK** (`infra/cobravoz_stack.py`) | Despliegue reproducible en `us-east-2` (API, Lambda, permisos IAM y tablas DynamoDB) |
| **API & Compute** | **Amazon API Gateway (HTTP API)** + **AWS Lambda (`Python 3.12`)** | Backend **FastAPI + Mangum** con baja latencia y bundling Linux reproducible |
| **Base de Datos** | **Amazon DynamoDB (`PAY_PER_REQUEST`)** | `CobrosTable` y `CitasTable` con GSI `codi_qr_id-index` y corte diario en hora CDMX (`UTC-6`) |
| **Voz en Tiempo Real** | **Google Gemini Live** (`POST /api/voice/token`) | Emite tokens efímeros; el navegador conecta directo y ejecuta tools de cobro, citas y resumen |
| **Pagos y Seguridad** | **CoDi vía API de Pey** + **Standard Webhooks (`whsec_`)** | Firma verificada (`webhook-id`, `webhook-timestamp`, `v1`) que marca pagado y confirma citas |

---

## Flujo en Vivo y Guardrails

1. **Dictado natural:** la dueña toca **Hablar** (o escribe) y pide `"Agenda a María el sábado a las 10 por tinte con $100 de adelanto"` o `"Cóbrale $0.01 a Ana por prueba"`.
2. **QR en pantalla:** CobraVoz genera el QR de CoDi mediante la API de Pey, lo muestra al cliente y anuncia *"Listo, el QR ya está en pantalla"*.
3. **Conciliación automática:** al pagarse desde la app bancaria, `/webhooks/pey` valida la firma `whsec_`, marca pagado el cobro (y confirma la cita si era apartado), actualiza **Ingresos / Conceptos / Pendientes** y lo anuncia por voz.

- **Guardrails financieros:** tope máximo configurable por cobro (`$2,000.00 MXN`), rate limit por IP (`15/min`), deduplicación de pendientes (`30s`) e idempotencia por `codiQrId`.
- **Calidad verificada:** **50 pruebas unitarias y evals** (`tests/test_app.py` + `tests/test_evals.py`) cubriendo parsing en español, webhooks firmados, cancelación/confirmación de citas y reglas de marca.

---

## Pruebas Locales y Despliegue AWS CDK

### Correr pruebas (`pytest`)

```powershell
cd C:\Users\UNMETRODELIBROS02\Desktop\cobravoz
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pytest.exe tests/test_app.py tests/test_evals.py
```

### Desplegar en AWS (`us-east-2`)

```powershell
cd C:\Users\UNMETRODELIBROS02\Desktop\cobravoz\infra
..\.venv\Scripts\pip.exe install -r requirements.txt
$env:AWS_PROFILE = "nextor-one"
$env:AWS_REGION = "us-east-2"
npx aws-cdk deploy CobraVozStack --app "..\.venv\Scripts\python.exe app.py" --require-approval never
```

---

## Anexo: Integración con WooCommerce (`WordPress Bounty`)

Como extensión secundaria del mismo stack AWS, este backend expone rutas dedicadas ([`app/routes/woo.py`](app/routes/woo.py)) respaldadas por la tabla físicamente aislada `TiendaCobrosTable` (sin mezclar registros, métricas ni avisos con CobraVoz) para el plugin open source de WooCommerce (`cobravoz-codi`):

- **Tienda demo en vivo:** https://tienda.funifay.com
- **Repositorio del plugin WordPress:** https://github.com/nextorsalinas/tienda-funifay

---

> *Proyecto independiente desarrollado para el Hackatón México 2026 (`pey.build`) que utiliza pagos con CoDi integrados mediante la API de Pey. No está afiliado ni respaldado oficialmente por Banco de México o Pey.*
