"""Repository for CobraVoz charges and appointments backed by Amazon DynamoDB with in-memory fallback."""

from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from threading import Lock
from typing import Any, Literal, Optional

from app.config import CATEGORIES, Settings
from app.models import (
    CategoriaResumen,
    ChargeStatus,
    CitaRecord,
    CitaStatus,
    CobroRecord,
    ResumenDia,
)

logger = logging.getLogger(__name__)
ACTIVE_CITA_STATUSES = {"agendada", "pendiente_adelanto", "confirmada"}
CODI_QR_INDEX = "codi_qr_id-index"
EXTERNAL_REF_INDEX = "external_ref-index"
MX_TZ = timezone(timedelta(hours=-6))
PeriodType = Literal["dia", "semana", "mes"]
_MESES_ES = (
    "",
    "Enero",
    "Febrero",
    "Marzo",
    "Abril",
    "Mayo",
    "Junio",
    "Julio",
    "Agosto",
    "Septiembre",
    "Octubre",
    "Noviembre",
    "Diciembre",
)


def _today_prefix() -> str:
    return datetime.now(MX_TZ).strftime("%Y-%m-%d")


def _is_same_mx_day(created_at: str, today_mx: str) -> bool:
    """Return True when an ISO-8601 timestamp falls on today_mx in Mexico City (UTC-6)."""
    return _in_mx_period(created_at, today_mx, "dia")


def _in_mx_period(created_at: str, today_mx: str, periodo: PeriodType = "dia") -> bool:
    """Return True when created_at falls within the requested MX calendar period."""
    try:
        today_date = datetime.strptime(today_mx, "%Y-%m-%d").date()
        dt = datetime.fromisoformat(created_at)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=timezone.utc)
        item_date = dt.astimezone(MX_TZ).date()
        if periodo == "semana":
            return (today_date - timedelta(days=6)) <= item_date <= today_date
        if periodo == "mes":
            return item_date.year == today_date.year and item_date.month == today_date.month
        return item_date == today_date
    except ValueError:
        if periodo == "mes":
            return created_at.startswith(today_mx[:7])
        return created_at.startswith(today_mx)


def _period_label(today_mx: str, periodo: PeriodType = "dia") -> str:
    """Format a human-readable Spanish label for the selected summary period."""
    if periodo == "dia":
        return today_mx
    try:
        today_date = datetime.strptime(today_mx, "%Y-%m-%d").date()
        if periodo == "semana":
            start = (today_date - timedelta(days=6)).strftime("%Y-%m-%d")
            return f"Últimos 7 días ({start} a {today_mx})"
        if periodo == "mes":
            return f"{_MESES_ES[today_date.month]} {today_date.year}"
    except ValueError:
        pass
    return today_mx


def utc_now_iso() -> str:
    """Return current UTC timestamp in ISO-8601 format."""
    return datetime.now(timezone.utc).isoformat()


def _to_dynamo(value: Any) -> Any:
    """Convert Python floats to Decimal and strip empty GSI keys for DynamoDB."""
    if isinstance(value, float):
        return Decimal(str(value))
    if isinstance(value, dict):
        result: dict[str, Any] = {}
        for k, v in value.items():
            if k in {"codi_qr_id", "external_ref"} and (v is None or v == ""):
                continue
            result[k] = _to_dynamo(v)
        return result
    if isinstance(value, list):
        return [_to_dynamo(item) for item in value]
    return value


def _from_dynamo(value: Any) -> Any:
    """Convert DynamoDB Decimals back to Python floats/ints."""
    if isinstance(value, Decimal):
        if value % 1 == 0:
            return int(value)
        return float(value)
    if isinstance(value, dict):
        return {k: _from_dynamo(v) for k, v in value.items()}
    if isinstance(value, list):
        return [_from_dynamo(item) for item in value]
    return value


class CobroRepository:
    """Persists and aggregates charges and appointments in Amazon DynamoDB or memory."""

    def __init__(self, settings: Settings, force_memory: bool = False) -> None:
        self._cobros_table_name = settings.dynamodb_cobros_table
        self._citas_table_name = settings.dynamodb_citas_table
        self._tienda_cobros_table_name = settings.dynamodb_tienda_cobros_table
        self._lock = Lock()
        self._memory: dict[str, CobroRecord] = {}
        self._memory_citas: dict[str, CitaRecord] = {}
        self._memory_tienda: dict[str, CobroRecord] = {}
        self._cobros_table: Any = None
        self._citas_table: Any = None
        self._tienda_cobros_table: Any = None
        self.backend_name = "memory"

        if not force_memory and (self._cobros_table_name or self._tienda_cobros_table_name):
            try:
                import boto3  # type: ignore

                dynamodb = boto3.resource("dynamodb", region_name=settings.aws_region)
                if self._cobros_table_name:
                    self._cobros_table = dynamodb.Table(self._cobros_table_name)
                if self._citas_table_name:
                    self._citas_table = dynamodb.Table(self._citas_table_name)
                if self._tienda_cobros_table_name:
                    self._tienda_cobros_table = dynamodb.Table(self._tienda_cobros_table_name)
                self.backend_name = "dynamodb"
                logger.info(
                    "CobroRepository initialized with DynamoDB region=%s cobros=%s citas=%s tienda=%s",
                    settings.aws_region,
                    self._cobros_table_name,
                    self._citas_table_name,
                    self._tienda_cobros_table_name,
                )
            except Exception as exc:
                logger.warning(
                    "DynamoDB unavailable (%s); using in-memory repository.",
                    exc,
                )

    def _fallback_to_memory(self, action: str, exc: Exception) -> None:
        logger.warning("DynamoDB %s failed (%s); falling back to memory.", action, exc)
        self._cobros_table = None
        self._citas_table = None
        self._tienda_cobros_table = None
        self.backend_name = "memory"

    # ------------------------------------------------------------------
    # Cobros
    # ------------------------------------------------------------------

    def create_cobro(self, record: CobroRecord) -> CobroRecord:
        """Store a new charge record."""
        if self._cobros_table is not None:
            try:
                self._cobros_table.put_item(Item=_to_dynamo(record.model_dump()))
                return record
            except Exception as exc:
                self._fallback_to_memory("write cobro", exc)

        with self._lock:
            self._memory[record.id] = record
        return record

    def get_cobro(self, cobro_id: str) -> Optional[CobroRecord]:
        """Retrieve a charge by its internal ID."""
        if self._cobros_table is not None:
            try:
                resp = self._cobros_table.get_item(Key={"id": cobro_id})
                item = resp.get("Item")
                if item:
                    return CobroRecord.model_validate(_from_dynamo(item))
                return None
            except Exception as exc:
                self._fallback_to_memory("read cobro", exc)

        with self._lock:
            return self._memory.get(cobro_id)

    def find_by_codi_qr_id(self, codi_qr_id: str) -> Optional[CobroRecord]:
        """Look up a charge by Pey's codiQrId."""
        if not codi_qr_id:
            return None
        if self._cobros_table is not None:
            try:
                from boto3.dynamodb.conditions import Key  # type: ignore

                resp = self._cobros_table.query(
                    IndexName=CODI_QR_INDEX,
                    KeyConditionExpression=Key("codi_qr_id").eq(codi_qr_id),
                    Limit=1,
                )
                items = resp.get("Items", [])
                if items:
                    return CobroRecord.model_validate(_from_dynamo(items[0]))
                return None
            except Exception as exc:
                self._fallback_to_memory("query cobro", exc)

        with self._lock:
            for item in self._memory.values():
                if item.codi_qr_id == codi_qr_id:
                    return item
        return None

    def find_by_external_ref(self, external_ref: str) -> Optional[CobroRecord]:
        """Look up a WooCommerce store charge by its external reference."""
        if not external_ref:
            return None
        if self._tienda_cobros_table is not None:
            try:
                from boto3.dynamodb.conditions import Key  # type: ignore

                resp = self._tienda_cobros_table.query(
                    IndexName=EXTERNAL_REF_INDEX,
                    KeyConditionExpression=Key("external_ref").eq(external_ref),
                    Limit=1,
                )
                items = resp.get("Items", [])
                if items:
                    return CobroRecord.model_validate(_from_dynamo(items[0]))
                return None
            except Exception as exc:
                self._fallback_to_memory("query tienda external_ref", exc)

        with self._lock:
            for item in self._memory_tienda.values():
                if item.external_ref == external_ref:
                    return item
        return None

    # ------------------------------------------------------------------
    # Tienda (WooCommerce) isolated charges
    # ------------------------------------------------------------------

    def create_tienda_cobro(self, record: CobroRecord) -> CobroRecord:
        """Store a WooCommerce charge record in the dedicated store table."""
        if self._tienda_cobros_table is not None:
            try:
                self._tienda_cobros_table.put_item(Item=_to_dynamo(record.model_dump()))
                return record
            except Exception as exc:
                self._fallback_to_memory("write tienda cobro", exc)

        with self._lock:
            self._memory_tienda[record.id] = record
        return record

    def get_tienda_cobro(self, cobro_id: str) -> Optional[CobroRecord]:
        """Retrieve a WooCommerce store charge by its internal ID."""
        if self._tienda_cobros_table is not None:
            try:
                resp = self._tienda_cobros_table.get_item(Key={"id": cobro_id})
                item = resp.get("Item")
                if item:
                    return CobroRecord.model_validate(_from_dynamo(item))
                return None
            except Exception as exc:
                self._fallback_to_memory("read tienda cobro", exc)

        with self._lock:
            return self._memory_tienda.get(cobro_id)

    def find_tienda_by_codi_qr_id(self, codi_qr_id: str) -> Optional[CobroRecord]:
        """Look up a WooCommerce store charge by Pey's codiQrId."""
        if not codi_qr_id:
            return None
        if self._tienda_cobros_table is not None:
            try:
                from boto3.dynamodb.conditions import Key  # type: ignore

                resp = self._tienda_cobros_table.query(
                    IndexName=CODI_QR_INDEX,
                    KeyConditionExpression=Key("codi_qr_id").eq(codi_qr_id),
                    Limit=1,
                )
                items = resp.get("Items", [])
                if items:
                    return CobroRecord.model_validate(_from_dynamo(items[0]))
                return None
            except Exception as exc:
                self._fallback_to_memory("query tienda cobro", exc)

        with self._lock:
            for item in self._memory_tienda.values():
                if item.codi_qr_id == codi_qr_id:
                    return item
        return None

    def update_tienda_status(
        self,
        cobro_id: str,
        estado: ChargeStatus,
        transaction_id: Optional[str] = None,
        paid_at: Optional[str] = None,
    ) -> Optional[CobroRecord]:
        """Update status and payment metadata of an existing WooCommerce store charge."""
        current = self.get_tienda_cobro(cobro_id)
        if current is None:
            return None

        updated = current.model_copy(
            update={
                "estado": estado,
                "transaction_id": transaction_id or current.transaction_id,
                "paid_at": paid_at or current.paid_at,
            }
        )
        if self._tienda_cobros_table is not None:
            try:
                self._tienda_cobros_table.put_item(Item=_to_dynamo(updated.model_dump()))
                return updated
            except Exception as exc:
                self._fallback_to_memory("update tienda cobro", exc)

        with self._lock:
            self._memory_tienda[cobro_id] = updated
        return updated

    def mark_tienda_paid_by_qr_id(
        self,
        codi_qr_id: str,
        transaction_id: str,
        paid_at: str,
    ) -> tuple[Optional[CobroRecord], bool]:
        """Idempotently mark a WooCommerce store charge as paid by its codiQrId."""
        existing = self.find_tienda_by_codi_qr_id(codi_qr_id)
        if existing is None:
            return None, False
        if existing.estado == "pagado":
            return existing, False
        updated = self.update_tienda_status(
            existing.id,
            estado="pagado",
            transaction_id=transaction_id,
            paid_at=paid_at,
        )
        return updated, True

    def list_today(
        self,
        categoria: Optional[str] = None,
        estado: Optional[str] = None,
        periodo: PeriodType = "dia",
    ) -> list[CobroRecord]:
        """List CobraVoz salon charges created in the requested MX period, newest first."""
        today = _today_prefix()
        items = self._list_all_raw()
        filtered = [
            item
            for item in items
            if not item.external_ref
            and _in_mx_period(item.created_at, today, periodo)
            and (categoria is None or item.categoria == categoria)
            and (estado is None or item.estado == estado)
        ]
        filtered.sort(key=lambda item: item.created_at, reverse=True)
        return filtered

    def update_status(
        self,
        cobro_id: str,
        estado: ChargeStatus,
        transaction_id: Optional[str] = None,
        paid_at: Optional[str] = None,
    ) -> Optional[CobroRecord]:
        """Update status and payment metadata of an existing charge."""
        current = self.get_cobro(cobro_id)
        if current is None:
            return None

        updated = current.model_copy(
            update={
                "estado": estado,
                "transaction_id": transaction_id or current.transaction_id,
                "paid_at": paid_at or current.paid_at,
            }
        )
        if self._cobros_table is not None:
            try:
                self._cobros_table.put_item(Item=_to_dynamo(updated.model_dump()))
                return updated
            except Exception as exc:
                self._fallback_to_memory("update cobro", exc)

        with self._lock:
            self._memory[cobro_id] = updated
        return updated

    def mark_paid_by_qr_id(
        self,
        codi_qr_id: str,
        transaction_id: str,
        paid_at: str,
    ) -> tuple[Optional[CobroRecord], bool]:
        """Idempotently mark a charge as paid by its codiQrId.

        Returns (record, newly_paid).
        """
        existing = self.find_by_codi_qr_id(codi_qr_id)
        if existing is None:
            return None, False
        if existing.estado == "pagado":
            return existing, False
        updated = self.update_status(
            existing.id,
            estado="pagado",
            transaction_id=transaction_id,
            paid_at=paid_at,
        )
        return updated, True

    # ------------------------------------------------------------------
    # Citas
    # ------------------------------------------------------------------

    def create_cita(self, record: CitaRecord) -> CitaRecord:
        """Store a new appointment record."""
        if self._citas_table is not None:
            try:
                self._citas_table.put_item(Item=_to_dynamo(record.model_dump()))
                return record
            except Exception as exc:
                self._fallback_to_memory("write cita", exc)

        with self._lock:
            self._memory_citas[record.id] = record
        return record

    def get_cita(self, cita_id: str) -> Optional[CitaRecord]:
        """Retrieve an appointment by its ID."""
        if self._citas_table is not None:
            try:
                resp = self._citas_table.get_item(Key={"id": cita_id})
                item = resp.get("Item")
                if item:
                    return CitaRecord.model_validate(_from_dynamo(item))
                return None
            except Exception as exc:
                self._fallback_to_memory("read cita", exc)

        with self._lock:
            return self._memory_citas.get(cita_id)

    def find_cita_by_codi_qr_id(self, codi_qr_id: str) -> Optional[CitaRecord]:
        """Look up an appointment linked to a CoDi QR ID."""
        if not codi_qr_id:
            return None
        if self._citas_table is not None:
            try:
                from boto3.dynamodb.conditions import Key  # type: ignore

                resp = self._citas_table.query(
                    IndexName=CODI_QR_INDEX,
                    KeyConditionExpression=Key("codi_qr_id").eq(codi_qr_id),
                    Limit=1,
                )
                items = resp.get("Items", [])
                if items:
                    return CitaRecord.model_validate(_from_dynamo(items[0]))
                return None
            except Exception as exc:
                self._fallback_to_memory("query cita", exc)

        with self._lock:
            for item in self._memory_citas.values():
                if item.codi_qr_id == codi_qr_id:
                    return item
        return None

    def list_citas(self, estado: Optional[str] = None) -> list[CitaRecord]:
        """List appointments sorted newest first."""
        items = self._list_all_citas_raw()
        filtered = [item for item in items if estado is None or item.estado == estado]
        filtered.sort(key=lambda item: item.created_at, reverse=True)
        return filtered

    def update_cita_status(
        self,
        cita_id: str,
        estado: CitaStatus,
        adelanto_pagado: Optional[bool] = None,
    ) -> Optional[CitaRecord]:
        """Update an appointment status and optional advance-payment flag."""
        current = self.get_cita(cita_id)
        if current is None:
            return None

        updated = current.model_copy(
            update={
                "estado": estado,
                "adelanto_pagado": (
                    current.adelanto_pagado if adelanto_pagado is None else adelanto_pagado
                ),
            }
        )
        if self._citas_table is not None:
            try:
                self._citas_table.put_item(Item=_to_dynamo(updated.model_dump()))
                return updated
            except Exception as exc:
                self._fallback_to_memory("update cita", exc)

        with self._lock:
            self._memory_citas[cita_id] = updated
        return updated

    def link_cobro_to_cita(
        self,
        cita_id: str,
        cobro_id: str,
        codi_qr_id: str,
        adelanto_monto: float,
    ) -> Optional[CitaRecord]:
        """Link a separately created advance charge to an existing appointment."""
        current = self.get_cita(cita_id)
        if current is None:
            return None

        next_estado: CitaStatus = (
            "pendiente_adelanto" if current.estado == "agendada" else current.estado
        )
        updated = current.model_copy(
            update={
                "cobro_id": cobro_id,
                "codi_qr_id": codi_qr_id,
                "adelanto_monto": round(adelanto_monto, 2),
                "estado": next_estado,
            }
        )
        if self._citas_table is not None:
            try:
                self._citas_table.put_item(Item=_to_dynamo(updated.model_dump()))
                return updated
            except Exception as exc:
                self._fallback_to_memory("link cobro to cita", exc)

        with self._lock:
            self._memory_citas[cita_id] = updated
        return updated

    def update_cita_fecha(
        self,
        cita_id: str,
        fecha_hora: str,
    ) -> Optional[CitaRecord]:
        """Update an appointment's scheduled date and time."""
        current = self.get_cita(cita_id)
        if current is None:
            return None

        updated = current.model_copy(update={"fecha_hora": fecha_hora})
        if self._citas_table is not None:
            try:
                self._citas_table.put_item(Item=_to_dynamo(updated.model_dump()))
                return updated
            except Exception as exc:
                self._fallback_to_memory("update cita fecha", exc)

        with self._lock:
            self._memory_citas[cita_id] = updated
        return updated

    def confirm_cita_by_qr_id(self, codi_qr_id: str) -> Optional[CitaRecord]:
        """Confirm an appointment automatically when its advance QR is paid."""
        cita = self.find_cita_by_codi_qr_id(codi_qr_id)
        if cita is None:
            return None
        return self.update_cita_status(cita.id, estado="confirmada", adelanto_pagado=True)

    # ------------------------------------------------------------------
    # Aggregation
    # ------------------------------------------------------------------

    def get_resumen_dia(self, periodo: PeriodType = "dia") -> ResumenDia:
        """Compute period totals, category breakdown, and active counts."""
        today = _today_prefix()
        period_records = self.list_today(periodo=periodo)
        pagados = [r for r in period_records if r.estado == "pagado"]
        pendientes = [r for r in period_records if r.estado == "pendiente"]
        adelantos = [r for r in period_records if r.tipo == "adelanto" and r.estado != "cancelado"]
        citas_activas = [c for c in self.list_citas() if c.estado in ACTIVE_CITA_STATUSES]

        total_pagado = round(sum(r.amount for r in pagados), 2)
        total_pendiente = round(sum(r.amount for r in pendientes), 2)

        totals_by_cat: dict[str, float] = {cat: 0.0 for cat in CATEGORIES}
        counts_by_cat: dict[str, int] = {cat: 0 for cat in CATEGORIES}
        for record in pagados:
            totals_by_cat[record.categoria] = round(
                totals_by_cat.get(record.categoria, 0.0) + record.amount, 2
            )
            counts_by_cat[record.categoria] = counts_by_cat.get(record.categoria, 0) + 1

        por_categoria: list[CategoriaResumen] = []
        for cat in CATEGORIES:
            cat_total = totals_by_cat[cat]
            pct = round((cat_total / total_pagado) * 100, 1) if total_pagado > 0 else 0.0
            por_categoria.append(
                CategoriaResumen(
                    categoria=cat,  # type: ignore[arg-type]
                    total=cat_total,
                    conteo=counts_by_cat[cat],
                    porcentaje=pct,
                )
            )

        return ResumenDia(
            fecha=_period_label(today, periodo),
            total_pagado=total_pagado,
            total_pendiente=total_pendiente,
            conteo_pagados=len(pagados),
            conteo_pendientes=len(pendientes),
            conteo_adelantos=len(adelantos),
            conteo_citas=len(citas_activas),
            por_categoria=por_categoria,
        )

    def _scan_table(self, table: Any) -> list[dict[str, Any]]:
        items: list[dict[str, Any]] = []
        resp = table.scan()
        items.extend(resp.get("Items", []))
        while "LastEvaluatedKey" in resp:
            resp = table.scan(ExclusiveStartKey=resp["LastEvaluatedKey"])
            items.extend(resp.get("Items", []))
        return items

    def _list_all_raw(self) -> list[CobroRecord]:
        if self._cobros_table is not None:
            try:
                raw_items = self._scan_table(self._cobros_table)
                return [CobroRecord.model_validate(_from_dynamo(item)) for item in raw_items]
            except Exception as exc:
                self._fallback_to_memory("scan cobros", exc)

        with self._lock:
            return list(self._memory.values())

    def _list_all_citas_raw(self) -> list[CitaRecord]:
        if self._citas_table is not None:
            try:
                raw_items = self._scan_table(self._citas_table)
                return [CitaRecord.model_validate(_from_dynamo(item)) for item in raw_items]
            except Exception as exc:
                self._fallback_to_memory("scan citas", exc)

        with self._lock:
            return list(self._memory_citas.values())
