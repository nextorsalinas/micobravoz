"""WooCommerce payment gateway routes (POST /cobros, GET /cobros/{ref}/qr.png, GET /cobros/{ref}/estado)."""

from __future__ import annotations

import base64
import binascii
import hmac
import io
from urllib.parse import quote

import qrcode
from fastapi import APIRouter, HTTPException, Request, Response

from app.models import CobroCreate, WooCobroCreate, WooCobroEstado, WooCobroResponse
from app.services.cobro_ops import execute_create_cobro
from app.services.guardrails import GuardrailViolation, get_client_ip
from app.services.pey import PeyAPIError

router = APIRouter(tags=["woocommerce"])


def _verify_woo_token(request: Request) -> None:
    """Validate optional Bearer token configured via WOOCOMMERCE_API_TOKEN."""
    expected = request.app.state.settings.woocommerce_api_token
    if not expected:
        return
    auth = request.headers.get("authorization", "").strip()
    token = auth[7:].strip() if auth.lower().startswith("bearer ") else ""
    if not token or not hmac.compare_digest(token, expected):
        raise HTTPException(status_code=401, detail="Token de autorización inválido")


def _public_base_url(request: Request) -> str:
    """Resolve the public HTTPS base URL behind API Gateway or reverse proxies."""
    host = (
        request.headers.get("x-forwarded-host")
        or request.headers.get("host")
        or request.base_url.netloc
    )
    proto = request.headers.get("x-forwarded-proto") or (
        "https" if "amazonaws.com" in host else request.url.scheme
    )
    return f"{proto}://{host}".rstrip("/")


@router.post("/cobros", response_model=WooCobroResponse)
async def create_woo_cobro(body: WooCobroCreate, request: Request) -> WooCobroResponse:
    """Create a CoDi QR charge for a WooCommerce order reference."""
    _verify_woo_token(request)
    referencia = body.referencia.strip()
    concepto = body.concepto.strip()
    cliente = (body.cliente or "").strip() or "Cliente tienda"
    if not referencia or not concepto:
        raise HTTPException(status_code=422, detail="referencia y concepto son obligatorios")

    try:
        request.app.state.rate_limiter.check(get_client_ip(request))
        payload = CobroCreate(
            amount=body.monto,
            concept=concepto,
            cliente=cliente,
            categoria="Otros",
            tipo="servicio",
            expiration=body.expiration,
            external_ref=referencia,
        )
        record = await execute_create_cobro(
            payload=payload,
            pey_client=request.app.state.pey_client,
            repo=request.app.state.repo,
            hub=request.app.state.hub,
            settings=request.app.state.settings,
        )
    except GuardrailViolation as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"error_type": exc.code, "message": exc.message},
        ) from exc
    except PeyAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code if 400 <= exc.status_code < 600 else 502,
            detail={
                "error_type": exc.error_type,
                "message": exc.message,
                "request_id": exc.request_id,
            },
        ) from exc

    qr_url = f"{_public_base_url(request)}/cobros/{quote(referencia, safe='')}/qr.png"
    return WooCobroResponse(
        id=record.id,
        referencia=referencia,
        codi_qr_id=record.codi_qr_id,
        num_ref=record.num_ref,
        estado=record.estado,
        qr_url=qr_url,
        qr_payload=record.qr_raw,
    )


@router.get("/cobros/{referencia}/qr.png")
async def get_woo_qr_png(referencia: str, request: Request) -> Response:
    """Serve the CoDi QR image as a real HTTPS PNG for WooCommerce thank-you pages."""
    record = request.app.state.repo.find_by_external_ref(referencia)
    if record is None:
        raise HTTPException(status_code=404, detail="QR no encontrado")

    png_bytes: bytes | None = None
    data_url = record.qr_image_data_url or ""
    prefix = "data:image/png;base64,"
    if data_url.startswith(prefix):
        try:
            png_bytes = base64.b64decode(data_url[len(prefix) :], validate=True)
        except (ValueError, binascii.Error):
            png_bytes = None

    if png_bytes is None and record.qr_raw:
        img = qrcode.make(record.qr_raw)
        buf = io.BytesIO()
        img.save(buf, format="PNG")
        png_bytes = buf.getvalue()

    if not png_bytes:
        raise HTTPException(status_code=404, detail="Imagen QR no disponible")

    return Response(
        content=png_bytes,
        media_type="image/png",
        headers={"Cache-Control": "public, max-age=300"},
    )


@router.get("/cobros/{referencia}/estado", response_model=WooCobroEstado)
async def get_woo_cobro_estado(referencia: str, request: Request) -> WooCobroEstado:
    """Return current payment status for a WooCommerce order reference."""
    _verify_woo_token(request)
    record = request.app.state.repo.find_by_external_ref(referencia)
    if record is None:
        raise HTTPException(status_code=404, detail="Cobro no encontrado")

    return WooCobroEstado(
        referencia=referencia,
        estado=record.estado,
        monto=record.amount,
        codi_qr_id=record.codi_qr_id,
        transaction_id=record.transaction_id,
        paid_at=record.paid_at,
    )
