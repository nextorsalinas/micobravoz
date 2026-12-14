"""REST routes for creating, parsing, listing, and summarizing charges."""

from __future__ import annotations

from typing import Literal, Optional

from fastapi import APIRouter, HTTPException, Query, Request

from app.config import CATEGORIES
from app.models import CobroCreate, CobroRecord, CobroTextRequest, ParsedCobro, ResumenDia
from app.services.cobro_ops import execute_create_cobro
from app.services.gemini_live import SYSTEM_INSTRUCTION, _build_live_tools
from app.services.guardrails import (
    GuardrailViolation,
    get_client_ip,
    validate_instruction_text,
)
from app.services.parser import parse_charge_instruction
from app.services.pey import PeyAPIError

router = APIRouter(prefix="/api", tags=["cobros"])


@router.post("/voice/token")
async def create_voice_token(request: Request) -> dict[str, object]:
    """Mint a short-lived ephemeral Gemini Live token for direct browser WebSocket."""
    settings = request.app.state.settings
    if not settings.gemini_api_key:
        raise HTTPException(status_code=503, detail="GEMINI_API_KEY no configurada")

    from google import genai

    try:
        client = genai.Client(
            api_key=settings.gemini_api_key,
            http_options={"api_version": "v1alpha"},
        )
        token = client.auth_tokens.create(config={"uses": 1})
    except Exception as exc:
        raise HTTPException(
            status_code=502,
            detail=f"No se pudo crear token de voz: {exc}",
        ) from exc

    return {
        "token": token.name,
        "model": f"models/{settings.gemini_live_model}",
        "system_instruction": SYSTEM_INSTRUCTION,
        "tools": _build_live_tools(),
    }


def _raise_guardrail(exc: GuardrailViolation) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"error_type": exc.code, "message": exc.message},
    ) from exc


@router.get("/health")
async def health(request: Request) -> dict[str, object]:
    """Return service readiness, active integrations, and guardrail limits."""
    settings = request.app.state.settings
    repo = request.app.state.repo
    return {
        "status": "ok",
        "app": "CobraVoz",
        "db_backend": repo.backend_name,
        "pey_configured": bool(settings.pey_api_key),
        "gemini_configured": settings.gemini_configured,
        "webhook_secret_configured": bool(settings.pey_webhook_secret),
        "tienda_table_isolated": bool(settings.dynamodb_tienda_cobros_table),
        "max_charge_amount": settings.max_charge_amount,
        "rate_limit_per_minute": settings.rate_limit_per_minute,
        "categories": list(CATEGORIES),
    }


@router.post("/cobros/parse", response_model=ParsedCobro)
async def parse_cobro(body: CobroTextRequest, request: Request) -> ParsedCobro:
    """Parse a natural language Spanish instruction without creating a QR."""
    try:
        clean_text = validate_instruction_text(body.text)
        return await parse_charge_instruction(clean_text, request.app.state.settings)
    except GuardrailViolation as exc:
        _raise_guardrail(exc)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc


@router.post("/cobros", response_model=CobroRecord)
async def create_cobro(body: CobroCreate, request: Request) -> CobroRecord:
    """Create a real CoDi QR charge via Pey and persist it."""
    try:
        request.app.state.rate_limiter.check(get_client_ip(request))
        return await execute_create_cobro(
            payload=body,
            pey_client=request.app.state.pey_client,
            repo=request.app.state.repo,
            hub=request.app.state.hub,
            settings=request.app.state.settings,
        )
    except GuardrailViolation as exc:
        _raise_guardrail(exc)
    except PeyAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code if 400 <= exc.status_code < 600 else 502,
            detail={
                "error_type": exc.error_type,
                "message": exc.message,
                "request_id": exc.request_id,
            },
        ) from exc


@router.post("/cobros/texto", response_model=CobroRecord)
async def create_cobro_from_text(body: CobroTextRequest, request: Request) -> CobroRecord:
    """Parse natural language text and immediately generate a CoDi QR."""
    try:
        request.app.state.rate_limiter.check(get_client_ip(request))
        clean_text = validate_instruction_text(body.text)
        parsed = await parse_charge_instruction(clean_text, request.app.state.settings)
    except GuardrailViolation as exc:
        _raise_guardrail(exc)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    create_payload = CobroCreate(
        amount=parsed.amount,
        concept=parsed.concept,
        cliente=parsed.cliente,
        categoria=parsed.categoria,
        tipo=parsed.tipo,
        cita_fecha=parsed.cita_fecha,
        expiration=body.expiration,
    )
    try:
        return await execute_create_cobro(
            payload=create_payload,
            pey_client=request.app.state.pey_client,
            repo=request.app.state.repo,
            hub=request.app.state.hub,
            settings=request.app.state.settings,
        )
    except GuardrailViolation as exc:
        _raise_guardrail(exc)
    except PeyAPIError as exc:
        raise HTTPException(
            status_code=exc.status_code if 400 <= exc.status_code < 600 else 502,
            detail={
                "error_type": exc.error_type,
                "message": exc.message,
                "request_id": exc.request_id,
            },
        ) from exc


@router.get("/cobros", response_model=list[CobroRecord])
async def list_cobros(
    request: Request,
    categoria: Optional[str] = Query(default=None),
    estado: Optional[str] = Query(default=None),
    periodo: Literal["dia", "semana", "mes"] = Query(default="dia"),
) -> list[CobroRecord]:
    """List charges in the selected period with optional category or status filter."""
    return request.app.state.repo.list_today(
        categoria=categoria, estado=estado, periodo=periodo
    )


@router.get("/cobros/{cobro_id}", response_model=CobroRecord)
async def get_cobro(cobro_id: str, request: Request) -> CobroRecord:
    """Return a single charge by ID."""
    record = request.app.state.repo.get_cobro(cobro_id)
    if record is None:
        raise HTTPException(status_code=404, detail="Cobro no encontrado")
    return record


@router.get("/resumen-dia", response_model=ResumenDia)
async def get_resumen_dia(
    request: Request,
    periodo: Literal["dia", "semana", "mes"] = Query(default="dia"),
) -> ResumenDia:
    """Return aggregated totals and category breakdown for dia, semana, or mes."""
    return request.app.state.repo.get_resumen_dia(periodo=periodo)


@router.post("/cobros/{cobro_id}/cancelar", response_model=CobroRecord)
async def cancel_cobro(cobro_id: str, request: Request) -> CobroRecord:
    """Mark a pending charge as cancelled."""
    repo = request.app.state.repo
    hub = request.app.state.hub
    existing = repo.get_cobro(cobro_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Cobro no encontrado")
    if existing.estado == "pagado":
        raise HTTPException(status_code=409, detail="No se puede cancelar un cobro ya pagado")

    updated = repo.update_status(cobro_id, estado="cancelado")
    assert updated is not None
    resumen = repo.get_resumen_dia()
    await hub.broadcast_ui("cobro_updated", updated.model_dump())
    await hub.broadcast_ui("resumen_updated", resumen.model_dump())
    return updated
