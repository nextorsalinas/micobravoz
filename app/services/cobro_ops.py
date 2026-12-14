"""Shared orchestration for creating charges, scheduling appointments, and broadcasting updates."""

from __future__ import annotations

import uuid
from typing import Optional

from app.config import Settings, get_settings
from app.models import CitaCreate, CitaRecord, CobroCreate, CobroRecord
from app.services.db import CobroRepository, utc_now_iso


def _normalize_client(name: str) -> str:
    return " ".join((name or "").lower().strip().split())
from app.services.guardrails import (
    check_cita_slot_available,
    find_recent_duplicate_pending,
    validate_amount,
)
from app.services.parser import classify_category, normalize_cita_fecha
from app.services.pey import PeyClient
from app.services.realtime import RealtimeHub


async def execute_create_cobro(
    payload: CobroCreate,
    pey_client: PeyClient,
    repo: CobroRepository,
    hub: RealtimeHub,
    settings: Optional[Settings] = None,
) -> CobroRecord:
    """Create a CoDi QR via Pey (with amount cap & deduplication), persist, and broadcast."""
    resolved = settings or get_settings()
    validated_amount = validate_amount(payload.amount, resolved.max_charge_amount)
    categoria = payload.categoria or classify_category(payload.concept)

    resolved_cita_id = payload.cita_id
    matched_cita: Optional[CitaRecord] = None

    if payload.external_ref:
        existing = repo.find_by_external_ref(payload.external_ref)
        if existing is not None:
            return existing
    else:
        duplicate = find_recent_duplicate_pending(
            repo=repo,
            amount=validated_amount,
            cliente=payload.cliente,
            concept=payload.concept,
            tipo=payload.tipo,
            window_seconds=resolved.dedup_window_seconds,
        )
        if duplicate is not None:
            await hub.broadcast_ui("cobro_created", duplicate.model_dump())
            return duplicate

        if payload.tipo == "adelanto" and not resolved_cita_id:
            target_client = _normalize_client(payload.cliente)
            for candidate in repo.list_citas():
                if (
                    candidate.estado in {"agendada", "pendiente_adelanto"}
                    and not candidate.adelanto_pagado
                    and not candidate.codi_qr_id
                    and _normalize_client(candidate.cliente) == target_client
                ):
                    matched_cita = candidate
                    resolved_cita_id = candidate.id
                    break

    qr_result = await pey_client.create_codi_qr(
        amount=validated_amount,
        concept=payload.concept,
        expiration=payload.expiration,
        num_ref=payload.num_ref,
    )
    record = CobroRecord(
        id=str(uuid.uuid4()),
        codi_qr_id=qr_result.codi_qr_id,
        num_ref=qr_result.num_ref,
        external_ref=payload.external_ref,
        amount=validated_amount,
        concept=payload.concept,
        cliente=payload.cliente,
        categoria=categoria,
        tipo=payload.tipo,
        cita_fecha=payload.cita_fecha,
        cita_id=resolved_cita_id,
        estado="pendiente",
        expiration=qr_result.expiration,
        qr_image_data_url=qr_result.qr_image_data_url,
        qr_raw=qr_result.qr_raw,
        created_at=utc_now_iso(),
    )
    repo.create_tienda_cobro(record) if payload.external_ref else repo.create_cobro(record)
    if payload.external_ref:
        return record

    updated_cita: Optional[CitaRecord] = None
    if matched_cita is not None:
        updated_cita = repo.link_cobro_to_cita(
            cita_id=matched_cita.id,
            cobro_id=record.id,
            codi_qr_id=record.codi_qr_id,
            adelanto_monto=record.amount,
        )

    resumen = repo.get_resumen_dia()
    await hub.broadcast_ui("cobro_created", record.model_dump())
    if updated_cita is not None:
        await hub.broadcast_ui("cita_updated", updated_cita.model_dump())
    await hub.broadcast_ui("resumen_updated", resumen.model_dump())
    return record


async def execute_schedule_cita(
    payload: CitaCreate,
    pey_client: PeyClient,
    repo: CobroRepository,
    hub: RealtimeHub,
    settings: Optional[Settings] = None,
) -> tuple[CitaRecord, Optional[CobroRecord]]:
    """Schedule an appointment and optionally generate a CoDi advance-payment QR."""
    resolved = settings or get_settings()
    cita_id = str(uuid.uuid4())
    categoria = payload.categoria or classify_category(payload.servicio)
    fecha_normalizada = normalize_cita_fecha(payload.fecha_hora)
    check_cita_slot_available(repo, fecha_normalizada)
    cobro_record: Optional[CobroRecord] = None

    if payload.adelanto_monto is not None and payload.adelanto_monto > 0:
        validated_adelanto = validate_amount(
            payload.adelanto_monto, resolved.max_charge_amount
        )
        qr_result = await pey_client.create_codi_qr(
            amount=validated_adelanto,
            concept=f"Adelanto: {payload.servicio}"[:40],
            expiration=payload.expiration,
        )
        cobro_record = CobroRecord(
            id=str(uuid.uuid4()),
            codi_qr_id=qr_result.codi_qr_id,
            num_ref=qr_result.num_ref,
            amount=validated_adelanto,
            concept=f"Adelanto: {payload.servicio}"[:120],
            cliente=payload.cliente,
            categoria=categoria,
            tipo="adelanto",
            cita_fecha=fecha_normalizada,
            cita_id=cita_id,
            estado="pendiente",
            expiration=qr_result.expiration,
            qr_image_data_url=qr_result.qr_image_data_url,
            qr_raw=qr_result.qr_raw,
            created_at=utc_now_iso(),
        )
        repo.create_cobro(cobro_record)

    cita = CitaRecord(
        id=cita_id,
        cliente=payload.cliente,
        servicio=payload.servicio,
        categoria=categoria,
        fecha_hora=fecha_normalizada,
        estado="pendiente_adelanto" if cobro_record is not None else "agendada",
        adelanto_monto=(
            round(payload.adelanto_monto, 2) if payload.adelanto_monto else None
        ),
        adelanto_pagado=False,
        cobro_id=cobro_record.id if cobro_record else None,
        codi_qr_id=cobro_record.codi_qr_id if cobro_record else None,
        notas=payload.notas,
        created_at=utc_now_iso(),
    )
    repo.create_cita(cita)

    resumen = repo.get_resumen_dia()
    await hub.broadcast_ui("cita_created", cita.model_dump())
    if cobro_record is not None:
        await hub.broadcast_ui("cobro_created", cobro_record.model_dump())
    await hub.broadcast_ui("resumen_updated", resumen.model_dump())
    return cita, cobro_record
