"""REST routes for appointments (Citas) and unified CobraVoz orchestration."""

from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, HTTPException, Query, Request

from app.models import (
    CitaCreate,
    CitaFechaUpdate,
    CitaRecord,
    CitaStatusUpdate,
    CobroCreate,
    CobroTextRequest,
    OrchestratorResult,
)
from app.services.cobro_ops import execute_create_cobro, execute_schedule_cita
from app.services.guardrails import (
    GuardrailViolation,
    check_cita_slot_available,
    get_client_ip,
    validate_instruction_text,
)
from app.services.parser import normalize_cita_fecha, parse_orchestrator_instruction
from app.services.pey import PeyAPIError

router = APIRouter(prefix="/api", tags=["citas", "orquestador"])


def _raise_guardrail(exc: GuardrailViolation) -> None:
    raise HTTPException(
        status_code=exc.status_code,
        detail={"error_type": exc.code, "message": exc.message},
    ) from exc


@router.get("/citas", response_model=list[CitaRecord])
async def list_citas(
    request: Request,
    estado: Optional[str] = Query(default=None),
) -> list[CitaRecord]:
    """List scheduled appointments, optionally filtered by status."""
    return request.app.state.repo.list_citas(estado=estado)


@router.post("/citas", response_model=OrchestratorResult)
async def create_cita(body: CitaCreate, request: Request) -> OrchestratorResult:
    """Schedule an appointment directly and optionally generate an advance-payment QR."""
    try:
        request.app.state.rate_limiter.check(get_client_ip(request))
        cita, cobro = await execute_schedule_cita(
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

    if cobro is not None:
        return OrchestratorResult(
            intent="cita_con_adelanto",
            cita=cita,
            cobro=cobro,
            message=f"Cita para {cita.cliente} ({cita.fecha_hora}) con QR de adelanto listo.",
        )
    return OrchestratorResult(
        intent="cita",
        cita=cita,
        message=f"Cita agendada para {cita.cliente} ({cita.fecha_hora}).",
    )


@router.post("/citas/{cita_id}/estado", response_model=CitaRecord)
async def update_cita_estado(
    cita_id: str, body: CitaStatusUpdate, request: Request
) -> CitaRecord:
    """Update an appointment status (e.g., confirmada, completada, cancelada)."""
    repo = request.app.state.repo
    hub = request.app.state.hub
    updated = repo.update_cita_status(cita_id, estado=body.estado)
    if updated is None:
        raise HTTPException(status_code=404, detail="Cita no encontrada")

    if body.estado == "cancelada" and updated.cobro_id:
        linked_cobro = repo.get_cobro(updated.cobro_id)
        if linked_cobro is not None and linked_cobro.estado == "pendiente":
            cancelled_cobro = repo.update_status(linked_cobro.id, estado="cancelado")
            if cancelled_cobro is not None:
                await hub.broadcast_ui("cobro_updated", cancelled_cobro.model_dump())

    resumen = repo.get_resumen_dia()
    await hub.broadcast_ui("cita_updated", updated.model_dump())
    await hub.broadcast_ui("resumen_updated", resumen.model_dump())
    return updated


@router.post("/citas/{cita_id}/fecha", response_model=CitaRecord)
async def update_cita_fecha(
    cita_id: str, body: CitaFechaUpdate, request: Request
) -> CitaRecord:
    """Reschedule an appointment to a new date/time with double-booking protection."""
    repo = request.app.state.repo
    hub = request.app.state.hub
    existing = repo.get_cita(cita_id)
    if existing is None:
        raise HTTPException(status_code=404, detail="Cita no encontrada")

    fecha_normalizada = normalize_cita_fecha(body.fecha_hora)
    try:
        check_cita_slot_available(repo, fecha_normalizada, exclude_cita_id=cita_id)
    except GuardrailViolation as exc:
        _raise_guardrail(exc)

    updated = repo.update_cita_fecha(cita_id, fecha_hora=fecha_normalizada)
    if updated is None:
        raise HTTPException(status_code=404, detail="Cita no encontrada")

    await hub.broadcast_ui("cita_updated", updated.model_dump())
    return updated


@router.post("/orquestar", response_model=OrchestratorResult)
async def orquestar_texto(body: CobroTextRequest, request: Request) -> OrchestratorResult:
    """Unified CobraVoz orchestrator endpoint for charges, advances, and appointments."""
    settings = request.app.state.settings
    pey_client = request.app.state.pey_client
    repo = request.app.state.repo
    hub = request.app.state.hub

    try:
        request.app.state.rate_limiter.check(get_client_ip(request))
        clean_text = validate_instruction_text(body.text)
        parsed = await parse_orchestrator_instruction(clean_text, settings)
    except GuardrailViolation as exc:
        _raise_guardrail(exc)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc

    try:
        if parsed.intent in {"cita", "cita_con_adelanto"}:
            cita_payload = CitaCreate(
                cliente=parsed.cliente,
                servicio=parsed.concept,
                categoria=parsed.categoria,
                fecha_hora=parsed.fecha_hora or "Por confirmar",
                adelanto_monto=parsed.amount if parsed.intent == "cita_con_adelanto" else None,
                expiration=body.expiration,
            )
            cita, cobro = await execute_schedule_cita(
                cita_payload, pey_client, repo, hub, settings=settings
            )
            msg = (
                f"Cita para {cita.cliente} ({cita.fecha_hora}) y QR de adelanto generados."
                if cobro is not None
                else f"Cita agendada para {cita.cliente} ({cita.fecha_hora})."
            )
            return OrchestratorResult(
                intent=parsed.intent,
                cita=cita,
                cobro=cobro,
                message=msg,
            )

        assert parsed.amount is not None
        cobro_payload = CobroCreate(
            amount=parsed.amount,
            concept=parsed.concept,
            cliente=parsed.cliente,
            categoria=parsed.categoria,
            tipo=parsed.tipo,
            cita_fecha=parsed.fecha_hora,
            expiration=body.expiration,
        )
        cobro = await execute_create_cobro(
            cobro_payload, pey_client, repo, hub, settings=settings
        )
        return OrchestratorResult(
            intent="cobro",
            cobro=cobro,
            message=f"Cobro QR de ${cobro.amount:,.2f} generado.",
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
