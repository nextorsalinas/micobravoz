# CobraVoz — Cobros y Citas por Voz Serverless en AWS (`pey.build`)

> **Un solo micrófono para agendar citas, generar QR de CoDi reales (vía API de Pey) y escuchar la confirmación del pago al instante** — diseñado para negocios de mostrador sobre una arquitectura 100% serverless con **AWS CDK, API Gateway, Lambda Python y DynamoDB**, que además impulsa la pasarela de WooCommerce de **Tienda Funifay** con aislamiento físico de datos.

- **App CobraVoz en vivo:** https://ijvd64bzfc.execute-api.us-east-2.amazonaws.com
- **Tienda WooCommerce Bounty en vivo:** https://tienda.funifay.com
- **Repositorio WordPress / WooCommerce (`cobravoz-codi v1.2.6`):** https://github.com/nextorsalinas/tienda-funifay

---

## Arquitectura Serverless en AWS (`us-east-2`)

```mermaid
flowchart LR
    subgraph S["1. CobraVoz (Salón · Voz + Texto)"]
        UI["PWA Móvil / Mostrador"] <-->|"WebSocket directo (token efímero)"| GEM["Google Gemini Live"]
        UI -->|"REST /api/*"| APIGW
    end

    subgraph W["2. Tienda Funifay (WordPress Bounty)"]
        WP["WooCommerce Blocks + HPOS (cobravoz-codi v1.2.6)"] -->|"/cobros · /qr.png · /estado"| APIGW
    end

    APIGW["Amazon API Gateway (HTTP API)"] --> L["AWS Lambda (Python 3.12 · FastAPI + Mangum)"]
    L -->|"Genera QR CoDi"| PEY["API de Pey (CoDi)"]
    PEY -->|"POST /webhooks/pey (Standard Webhooks)"| APIGW

    L -->|"Salón"| D1["DynamoDB: CobrosTable + CitasTable"]
    L -->|"Tienda (aislada)"| D2["DynamoDB: TiendaCobrosTable"]
```

---

## Stack Tecnológico

| Capa | Tecnología | Uso clave |
|---|---|---|
| **Infraestructura (IaC)** | **AWS CDK** (`infra/cobravoz_stack.py`) | Define stack completo en `us-east-2` (API, Lambda, permisos IAM y 3 tablas DynamoDB) |
| **API & Compute** | **Amazon API Gateway (HTTP API)** + **AWS Lambda (`Python 3.12`)** | Backend **FastAPI + Mangum** con baja latencia y bundling reproducible (`infra/build_lambda.py`) |
| **Base de Datos** | **Amazon DynamoDB (`PAY_PER_REQUEST`)** | `CobrosTable`, `CitasTable` y `TiendaCobrosTable` con GSIs `codi_qr_id-index` y `external_ref-index` |
| **Voz en Tiempo Real** | **Google Gemini Live** (`POST /api/voice/token`) | Emite tokens efímeros (`v1alpha`); el navegador abre WebSocket directo y ejecuta tools de cobro/citas |
| **Pagos y Seguridad** | **CoDi vía API de Pey** + **Standard Webhooks (`whsec_`)** | Firma verificada (`webhook-id`, `webhook-timestamp`, `v1`) con enrutamiento estricto por tabla |
| **E-commerce Bounty** | **WordPress + WooCommerce 11.3** (`app/routes/woo.py`) | Endpoints dedicados (`/cobros`, `/cobros/{ref}/qr.png` binario PNG, `/estado`) sin contaminar métricas del salón |

---

## Seguridad, Guardrails y Calidad

- **Aislamiento físico por tabla:** las órdenes de `tienda.funifay.com` viven únicamente en `TiendaCobrosTable` y nunca aparecen en los ingresos ni alertas de voz de CobraVoz.
- **Guardrails financieros:** tope máximo configurable por cobro (`$2,000.00 MXN`), rate limit por IP (`15/min`), deduplicación de QRs pendientes (`30s`) e idempotencia exacta por `external_ref` y `codiQrId`.
- **Calidad automatizada:** **50 pruebas unitarias y evals** (`tests/test_app.py` + `tests/test_evals.py`) cubriendo parsing en español, webhooks firmados, citas/adelantos, aislamiento de tablas y contenido del plugin WooCommerce.

---

## Pruebas locales y Despliegue AWS CDK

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

> *Proyecto independiente desarrollado para el Hackatón México 2026 (`pey.build`) que utiliza pagos con CoDi mediante la API de Pey. No está afiliado ni respaldado oficialmente por Banco de México o Pey.*
