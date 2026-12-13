# CobraVoz on AWS

Harness de cobro presencial por voz y texto para negocios de mostrador, impulsado por **CoDi vía Pey**, **Gemini** y **AWS (CDK + API Gateway + Lambda Python + DynamoDB)** en `us-east-2`.

## Arquitectura AWS (Pey Bounty)

- **Infraestructura:** AWS CDK (`infra/cobravoz_stack.py`)
- **APIs:** Amazon API Gateway (HTTP API) + AWS Lambda (Python 3.12 + FastAPI + Mangum)
- **Base de datos:** Amazon DynamoDB (`CobrosTable` y `CitasTable` con índice `codi_qr_id-index`, modo `PAY_PER_REQUEST`)
- **Pagos:** CoDi vía Pey (`POST https://api.pey.mx/codi/qr` y webhook firmado `POST /webhooks/pey`)

## Pruebas locales

```powershell
cd C:\Users\UNMETRODELIBROS02\Desktop\cobravoz
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\pytest.exe -v
```

## Despliegue con AWS CDK (`us-east-2`)

```powershell
cd C:\Users\UNMETRODELIBROS02\Desktop\cobravoz\infra
..\.venv\Scripts\pip.exe install -r requirements.txt
$env:AWS_PROFILE = "nextor-one"
$env:AWS_REGION = "us-east-2"
npx aws-cdk bootstrap aws://040189803161/us-east-2
npx aws-cdk deploy --require-approval never
```
