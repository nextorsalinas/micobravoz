"""Automated tests for CobraVoz orchestrator, appointments, Pey client, and webhooks."""

from __future__ import annotations

import base64
import hashlib
import hmac
import json
import zipfile
from pathlib import Path

import httpx
from fastapi.testclient import TestClient

from app.config import Settings
from app.main import create_app
from app.models import CobroRecord, normalize_expiration
from app.services.db import CobroRepository
from app.services.gemini_live import SYSTEM_INSTRUCTION
from app.services.parser import parse_orchestrator_with_rules, parse_with_rules
from app.services.pey import PeyClient, verify_webhook_signature


def _test_settings(webhook_secret: str = "whsec_test_123") -> Settings:
    return Settings(
        pey_api_key="sk_test_dummy",
        pey_api_base_url="https://api.pey.mx",
        pey_webhook_secret=webhook_secret,
        gemini_api_key="",
        gemini_live_model="gemini-2.5-flash-native-audio-preview-12-2025",
        gemini_text_model="gemini-2.5-flash",
        aws_region="us-east-2",
        dynamodb_cobros_table="",
        dynamodb_citas_table="",
    )


def _mock_pey_transport() -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path == "/codi/qr"
        payload = json.loads(request.content.decode("utf-8"))
        assert payload["expiration"] == 0 or payload["expiration"] >= 360
        return httpx.Response(
            200,
            json={
                "codiQrId": f"01TESTQR{payload['numRef']}",
                "numRef": payload["numRef"],
                "qr": "codi://pay?ref=" + payload["numRef"],
            },
        )

    return httpx.MockTransport(handler)


def test_health_and_index_html() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    health = client.get("/api/health")
    assert health.status_code == 200
    body = health.json()
    assert body["app"] == "CobraVoz"
    assert body["db_backend"] == "memory"
    assert body["categories"] == [
        "Peinados",
        "Cortes",
        "Uñas",
        "Maquillaje",
        "Servicio capilar",
        "Otros",
    ]

    page = client.get("/")
    assert page.status_code == 200
    assert "CobraVoz" in page.text
    for text_item in (
        "Peinados",
        "Cortes",
        "Uñas",
        "Maquillaje",
        "Servicio capilar",
        "Citas",
        "Adelantos",
        "Por cobrar",
        "Iniciar conversación",
        "voice-pill-btn",
        "orb-waves",
    ):
        assert text_item in page.text
    assert "voice-session-bar" not in page.text
    assert "transcript-box" not in page.text
    assert "realtime-dock" not in page.text
    assert "bottom-sheet" not in page.text
    assert "voice-status" not in page.text
    assert "Reservas y citas agendadas del salón" in page.text
    assert "Esperando adelanto" not in page.text
    assert "al recibir el pago CoDi" not in page.text
    assert "login-gate" in page.text
    assert "hero-split" in page.text
    assert "hero-panel-blue" in page.text
    assert "hero-panel-photo" in page.text
    assert "hero-salon.jpg" in page.text
    assert "login-menu-btn" in page.text
    assert "login-drawer" in page.text
    assert "Agenda y cobra" in page.text
    assert "POR VOZ" in page.text
    assert "24/7 Activo" in page.text
    assert "hero-examples" in page.text
    assert "salon-pulse" not in page.text
    assert "hero-demo-btn" not in page.text
    assert "hero-cta-demo-btn" not in page.text
    assert "hero-salon-badge" not in page.text
    assert "login-orb-emblem" not in page.text
    assert "login-google-btn" not in page.text
    assert "login-apple-btn" not in page.text
    assert page.text.count("demo-access-btn") == 1
    assert page.text.index("demo-access-btn") < page.text.index("login-form")
    assert "Probar demo" in page.text
    assert "Sin login" not in page.text
    assert "cuenta de pruebas productiva" in page.text
    assert "$0.01 MXN" in page.text
    assert "movimientos reales no reembolsables" in page.text
    assert 'class="splash hidden"' in page.text
    assert "Pinker" in SYSTEM_INSTRUCTION
    assert "pausado" in SYSTEM_INSTRUCTION.lower()
    assert "codi" not in page.text.lower()
    assert "pey" not in page.text.lower()
    assert "codi" not in SYSTEM_INSTRUCTION.lower()
    assert "pey" not in SYSTEM_INSTRUCTION.lower()


def test_parser_categories_and_adelanto() -> None:
    p1 = parse_with_rules("Cobra $350 a Sofía por peinado")
    assert p1.amount == 350.0
    assert p1.cliente == "Sofía"
    assert p1.categoria == "Peinados"
    assert p1.tipo == "servicio"

    p2 = parse_with_rules("Cobra $180 a Luis por corte")
    assert p2.categoria == "Cortes"

    p3 = parse_with_rules("Cobra $280 a Carla por gelish en uñas")
    assert p3.categoria == "Uñas"

    p4 = parse_with_rules("Cobra $100 de apartado a Laura para el sábado por maquillaje")
    assert p4.amount == 100.0
    assert p4.cliente == "Laura"
    assert p4.categoria == "Maquillaje"
    assert p4.tipo == "adelanto"
    assert p4.cita_fecha is not None and "sábado" in p4.cita_fecha.lower()

    p4b = parse_with_rules("Cobra $150 de adelanto a Elena por tinte")
    assert p4b.tipo == "adelanto"
    assert p4b.categoria == "Servicio capilar"

    p5 = parse_with_rules("Cobra $250 a Ana por tinte")
    assert p5.categoria == "Servicio capilar"

    p6 = parse_with_rules("Cobra $95 por shampoo")
    assert p6.categoria == "Otros"

    orch_cita = parse_orchestrator_with_rules("Agenda cita a Laura el sábado a las 11 por maquillaje")
    assert orch_cita.intent == "cita"
    assert orch_cita.cliente == "Laura"
    assert orch_cita.categoria == "Maquillaje"
    assert orch_cita.fecha_hora is not None and "sábado" in orch_cita.fecha_hora.lower()

    orch_adelanto = parse_orchestrator_with_rules(
        "Agenda cita a Laura el sábado a las 11 por maquillaje con $100 de adelanto"
    )
    assert orch_adelanto.intent == "cita_con_adelanto"
    assert orch_adelanto.amount == 100.0
    assert orch_adelanto.categoria == "Maquillaje"


def test_expiration_normalization_and_hmac_verification() -> None:
    assert normalize_expiration(300) == 360
    assert normalize_expiration(600) == 600
    assert normalize_expiration(0) == 0

    raw = b'{"type":"codi.qr.payment_received","codiQrId":"qr1"}'
    secret = "my_secret"
    digest = hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()

    assert verify_webhook_signature(raw, f"v1,{digest}", secret)
    assert verify_webhook_signature(raw, f"v1={digest}", secret)
    assert not verify_webhook_signature(raw, "v1,deadbeef", secret)


def test_end_to_end_charge_and_idempotent_webhook() -> None:
    secret = "whsec_e2e"
    settings = _test_settings(webhook_secret=secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    created_resp = client.post(
        "/api/cobros/texto",
        json={"text": "Cobra $250 a Ana por tinte", "expiration": 300},
    )
    assert created_resp.status_code == 200
    created = created_resp.json()
    assert created["expiration"] == 360
    assert created["categoria"] == "Servicio capilar"
    assert created["estado"] == "pendiente"
    assert created["qr_image_data_url"].startswith("data:image/png;base64,")

    resumen_before = client.get("/api/resumen-dia").json()
    assert resumen_before["total_pagado"] == 0.0
    assert resumen_before["total_pendiente"] == 250.0
    assert resumen_before["conteo_pendientes"] == 1

    webhook_payload = json.dumps(
        {
            "amount": 250,
            "apiKeyId": "01KEY",
            "codiQrId": created["codi_qr_id"],
            "concept": "tinte",
            "datePaid": 1790724818,
            "numRef": created["num_ref"],
            "transactionId": "01TXN999",
            "type": "codi.qr.payment_received",
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), webhook_payload, hashlib.sha256).hexdigest()

    wh1 = client.post(
        "/webhooks/pey",
        content=webhook_payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert wh1.status_code == 200
    assert wh1.json()["newly_paid"] is True
    assert wh1.json()["estado"] == "pagado"

    wh2 = client.post(
        "/webhooks/pey",
        content=webhook_payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert wh2.status_code == 200
    assert wh2.json()["newly_paid"] is False

    resumen_after = client.get("/api/resumen-dia").json()
    assert resumen_after["total_pagado"] == 250.0
    assert resumen_after["total_pendiente"] == 0.0
    assert resumen_after["conteo_pagados"] == 1
    capilar = next(
        c for c in resumen_after["por_categoria"] if c["categoria"] == "Servicio capilar"
    )
    assert capilar["total"] == 250.0
    assert capilar["conteo"] == 1
    assert capilar["porcentaje"] == 100.0


def test_orchestrator_cita_without_adelanto() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    resp = client.post(
        "/api/orquestar",
        json={"text": "Agenda cita a Sofía el viernes a las 4 pm por peinado"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "cita"
    assert body["cobro"] is None
    assert body["cita"]["cliente"] == "Sofía"
    assert body["cita"]["categoria"] == "Peinados"
    assert body["cita"]["estado"] == "agendada"

    citas = client.get("/api/citas").json()
    assert len(citas) == 1
    assert citas[0]["estado"] == "agendada"


def test_orchestrator_cita_with_adelanto_confirms_on_webhook() -> None:
    secret = "whsec_cita"
    settings = _test_settings(webhook_secret=secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    resp = client.post(
        "/api/orquestar",
        json={"text": "Agenda cita a Laura el sábado a las 11 por maquillaje con $100 de adelanto"},
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["intent"] == "cita_con_adelanto"
    assert body["cobro"]["tipo"] == "adelanto"
    assert body["cobro"]["amount"] == 100.0
    assert body["cita"]["estado"] == "pendiente_adelanto"
    assert body["cita"]["adelanto_pagado"] is False

    payload = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "codiQrId": body["cobro"]["codi_qr_id"],
            "transactionId": "01TXNCITA",
            "datePaid": 1790724818,
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

    wh = client.post(
        "/webhooks/pey",
        content=payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert wh.status_code == 200
    assert wh.json()["newly_paid"] is True

    citas = client.get("/api/citas").json()
    assert citas[0]["estado"] == "confirmada"
    assert citas[0]["adelanto_pagado"] is True

    resumen = client.get("/api/resumen-dia").json()
    assert resumen["total_pagado"] == 100.0
    assert resumen["conteo_adelantos"] == 1
    assert resumen["conteo_citas"] == 1


def test_webhook_root_alias_and_wrapped_payload() -> None:
    secret = "whsec_alias"
    settings = _test_settings(webhook_secret=secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    created = client.post("/api/cobros/texto", json={"text": "Cobra $180 a Luis por corte"}).json()
    payload = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "data": {
                "codiQrId": created["codi_qr_id"],
                "transactionId": "01TXNALIAS",
                "datePaid": 1790724818,
            },
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()

    resp = client.post(
        "/webhooks",
        content=payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert resp.status_code == 200
    assert resp.json()["newly_paid"] is True
    assert resp.json()["estado"] == "pagado"


def test_pwa_manifest_and_service_worker() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    manifest_resp = client.get("/manifest.webmanifest")
    assert manifest_resp.status_code == 200
    assert "codi" not in manifest_resp.text.lower()
    assert "pey" not in manifest_resp.text.lower()
    manifest = manifest_resp.json()
    assert manifest["short_name"] == "CobraVoz"
    assert manifest["display"] == "standalone"
    assert manifest["theme_color"] == "#0ea5e9"
    assert len(manifest["icons"]) == 2

    sw_resp = client.get("/sw.js")
    assert sw_resp.status_code == 200
    assert sw_resp.headers.get("service-worker-allowed") == "/"

    for icon_path in ("/static/icons/icon-192.png", "/static/icons/icon-512.png", "/static/icons/apple-touch-icon.png"):
        icon_resp = client.get(icon_path)
        assert icon_resp.status_code == 200
        assert icon_resp.content[:4] == b"\x89PNG"


def test_get_cobro_by_id_and_not_found() -> None:
    secret = "whsec_get"
    settings = _test_settings(webhook_secret=secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    missing = client.get("/api/cobros/no-existe-123")
    assert missing.status_code == 404

    created = client.post("/api/cobros/texto", json={"text": "Cobra $220 a Ana por corte"}).json()
    fetched_pending = client.get(f"/api/cobros/{created['id']}")
    assert fetched_pending.status_code == 200
    assert fetched_pending.json()["estado"] == "pendiente"

    payload = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "codiQrId": created["codi_qr_id"],
            "transactionId": "01TXNGET",
            "datePaid": 1790724818,
        }
    ).encode("utf-8")
    sig = hmac.new(secret.encode("utf-8"), payload, hashlib.sha256).hexdigest()
    wh = client.post(
        "/webhooks/pey",
        content=payload,
        headers={"webhook-signature": f"v1,{sig}", "Content-Type": "application/json"},
    )
    assert wh.status_code == 200

    fetched_paid = client.get(f"/api/cobros/{created['id']}")
    assert fetched_paid.status_code == 200
    assert fetched_paid.json()["estado"] == "pagado"
    assert fetched_paid.json()["transaction_id"] == "01TXNGET"


def test_voice_js_uses_ephemeral_token_endpoint() -> None:
    root = Path(__file__).resolve().parent.parent
    voice_js = root / "static" / "voice.js"
    app_js = root / "static" / "app.js"
    content = voice_js.read_text(encoding="utf-8")
    app_content = app_js.read_text(encoding="utf-8")
    assert "/api/voice/token" in content
    assert "BidiGenerateContentConstrained" in content
    assert "/ws/voice" not in content
    assert "suppressNextAiTurn" not in content
    assert "reagendar_cita" in content
    assert "listo, el qr ya está en pantalla" in SYSTEM_INSTRUCTION.lower()
    assert "moneda nacional" in SYSTEM_INSTRUCTION.lower()
    assert "reagendar_cita" in SYSTEM_INSTRUCTION.lower()
    assert 'currency: "MXN"' not in app_content
    assert "state.cobros" not in app_content
    assert "state.movimientos" in app_content
    assert "paidMovimientos" in app_content


def test_list_today_uses_cdmx_timezone(monkeypatch) -> None:
    settings = _test_settings()
    repo = CobroRepository(settings, force_memory=True)
    monkeypatch.setattr("app.services.db._today_prefix", lambda: "2026-12-13")

    # 01:00 UTC on Dec 14 == 19:00 CDMX (UTC-6) on Dec 13 -> belongs to Dec 13 CDMX
    repo.create_cobro(
        CobroRecord(
            id="cobro-mx-night",
            codi_qr_id="qr-mx-1",
            num_ref="11111",
            amount=180.0,
            concept="Corte nocturno",
            cliente="Sofía",
            categoria="Cortes",
            tipo="servicio",
            estado="pagado",
            created_at="2026-12-14T01:00:00+00:00",
        )
    )
    # 07:00 UTC on Dec 14 == 01:00 CDMX (UTC-6) on Dec 14 -> next CDMX day
    repo.create_cobro(
        CobroRecord(
            id="cobro-mx-next",
            codi_qr_id="qr-mx-2",
            num_ref="22222",
            amount=250.0,
            concept="Tinte siguiente",
            cliente="Ana",
            categoria="Servicio capilar",
            tipo="servicio",
            estado="pagado",
            created_at="2026-12-14T07:00:00+00:00",
        )
    )

    items = repo.list_today()
    assert [item.id for item in items] == ["cobro-mx-night"]


def test_standard_webhooks_signature_verification_and_endpoint() -> None:
    raw_key = b"standard_webhooks_test_secret_32"
    secret = "whsec_" + base64.b64encode(raw_key).decode("ascii")
    settings = _test_settings(webhook_secret=secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    created = client.post("/api/cobros/texto", json={"text": "Cobra $1.00 a Ana por prueba"}).json()
    raw_body = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "codiQrId": created["codi_qr_id"],
            "transactionId": "01TXNSTDWH",
            "datePaid": 1790724818,
        }
    ).encode("utf-8")

    webhook_id = "msg_2testStdWh001"
    webhook_ts = "1790724820"
    signed_payload = f"{webhook_id}.{webhook_ts}.".encode("utf-8") + raw_body
    sig_b64 = base64.b64encode(
        hmac.new(raw_key, signed_payload, hashlib.sha256).digest()
    ).decode("ascii")

    assert verify_webhook_signature(
        raw_body,
        f"v1,{sig_b64}",
        secret,
        webhook_id=webhook_id,
        webhook_timestamp=webhook_ts,
    )

    bad = client.post(
        "/webhooks/pey",
        content=raw_body,
        headers={
            "webhook-id": webhook_id,
            "webhook-timestamp": webhook_ts,
            "webhook-signature": "v1,aW52YWxpZHNpZw==",
            "Content-Type": "application/json",
        },
    )
    assert bad.status_code == 401

    ok = client.post(
        "/webhooks/pey",
        content=raw_body,
        headers={
            "webhook-id": webhook_id,
            "webhook-timestamp": webhook_ts,
            "webhook-signature": f"v1,{sig_b64}",
            "Content-Type": "application/json",
        },
    )
    assert ok.status_code == 200
    assert ok.json()["newly_paid"] is True
    assert ok.json()["estado"] == "pagado"


def test_cancel_cita_removes_from_indicators_and_cancels_pending_adelanto() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    created = client.post(
        "/api/orquestar",
        json={"text": "Agenda cita a Laura el sábado a las 11 por maquillaje con $100 de adelanto"},
    )
    assert created.status_code == 200
    data = created.json()
    cita_id = data["cita"]["id"]
    cobro_id = data["cobro"]["id"]

    resumen_before = client.get("/api/resumen-dia").json()
    assert resumen_before["conteo_citas"] == 1
    assert resumen_before["conteo_pendientes"] == 1
    assert resumen_before["conteo_adelantos"] == 1
    assert resumen_before["total_pendiente"] == 100.0

    cancelled = client.post(f"/api/citas/{cita_id}/estado", json={"estado": "cancelada"})
    assert cancelled.status_code == 200
    assert cancelled.json()["estado"] == "cancelada"

    resumen_after = client.get("/api/resumen-dia").json()
    assert resumen_after["conteo_citas"] == 0
    assert resumen_after["conteo_pendientes"] == 0
    assert resumen_after["conteo_adelantos"] == 0
    assert resumen_after["total_pendiente"] == 0.0

    cobro_after = client.get(f"/api/cobros/{cobro_id}").json()
    assert cobro_after["estado"] == "cancelado"


def test_woocommerce_checkout_qr_polling_and_webhook_relay(monkeypatch) -> None:
    raw_key = b"woo_standard_webhooks_secret_32"
    wh_secret = "whsec_" + base64.b64encode(raw_key).decode("ascii")
    settings = Settings(
        pey_api_key="sk_test_dummy",
        pey_api_base_url="https://api.pey.mx",
        pey_webhook_secret=wh_secret,
        gemini_api_key="",
        gemini_live_model="gemini-2.5-flash-native-audio-preview-12-2025",
        gemini_text_model="gemini-2.5-flash",
        aws_region="us-east-2",
        dynamodb_cobros_table="",
        dynamodb_citas_table="",
        woocommerce_webhook_url="https://tienda.funifay.com/wp-json/cobravoz/v1/webhook",
        woocommerce_webhook_secret="woo_secret_xyz",
    )
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    captured: list[dict[str, object]] = []

    async def _fake_post_woo_webhook(url: str, payload: dict[str, str], headers: dict[str, str]):
        captured.append({"url": url, "json": payload, "headers": headers})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr("app.routes.webhooks._post_woo_webhook", _fake_post_woo_webhook)

    created = client.post(
        "/cobros",
        json={"monto": 150.0, "concepto": "Pedido #12", "referencia": "WC-12-ABC123"},
        headers={"X-Forwarded-Proto": "https", "X-Forwarded-Host": "api.ejemplo.aws"},
    )
    assert created.status_code == 200
    body = created.json()
    assert body["referencia"] == "WC-12-ABC123"
    assert body["estado"] == "pendiente"
    assert body["qr_url"] == "https://api.ejemplo.aws/cobros/WC-12-ABC123/qr.png"
    assert body["qr_payload"].startswith("codi://pay?")

    qr_img = client.get("/cobros/WC-12-ABC123/qr.png")
    assert qr_img.status_code == 200
    assert qr_img.headers["content-type"] == "image/png"
    assert qr_img.content[:8] == b"\x89PNG\r\n\x1a\n"

    estado_before = client.get("/cobros/WC-12-ABC123/estado")
    assert estado_before.status_code == 200
    assert estado_before.json()["estado"] == "pendiente"

    raw_body = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "codiQrId": body["codi_qr_id"],
            "transactionId": "01TXNWOO1",
            "datePaid": 1790724818,
        }
    ).encode("utf-8")
    wh_id = "msg_woo_001"
    wh_ts = "1790724820"
    sig_b64 = base64.b64encode(
        hmac.new(raw_key, f"{wh_id}.{wh_ts}.".encode("utf-8") + raw_body, hashlib.sha256).digest()
    ).decode("ascii")

    wh_resp = client.post(
        "/webhooks/pey",
        content=raw_body,
        headers={
            "webhook-id": wh_id,
            "webhook-timestamp": wh_ts,
            "webhook-signature": f"v1,{sig_b64}",
            "Content-Type": "application/json",
        },
    )
    assert wh_resp.status_code == 200
    assert wh_resp.json()["newly_paid"] is True

    estado_after = client.get("/cobros/WC-12-ABC123/estado")
    assert estado_after.status_code == 200
    assert estado_after.json()["estado"] == "pagado"
    assert estado_after.json()["monto"] == 150.0
    assert estado_after.json()["transaction_id"] == "01TXNWOO1"

    assert len(captured) == 1
    assert captured[0]["url"] == "https://tienda.funifay.com/wp-json/cobravoz/v1/webhook"
    assert captured[0]["json"]["referencia"] == "WC-12-ABC123"
    assert captured[0]["json"]["estado"] == "pagado"
    assert captured[0]["json"]["monto"] == 150.0
    assert captured[0]["headers"]["X-Cobravoz-Secret"] == "woo_secret_xyz"


def test_woocommerce_external_ref_idempotency_and_no_collision() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    r1 = client.post(
        "/cobros",
        json={"monto": 100.0, "concepto": "Pedido #1", "referencia": "WC-1-AAA111"},
    )
    r1_dup = client.post(
        "/cobros",
        json={"monto": 100.0, "concepto": "Pedido #1", "referencia": "WC-1-AAA111"},
    )
    r2_new = client.post(
        "/cobros",
        json={"monto": 100.0, "concepto": "Pedido #1", "referencia": "WC-1-BBB222"},
    )

    assert r1.status_code == 200
    assert r1_dup.status_code == 200
    assert r2_new.status_code == 200
    assert r1.json()["id"] == r1_dup.json()["id"]
    assert r1.json()["codi_qr_id"] == r1_dup.json()["codi_qr_id"]
    assert r2_new.json()["id"] != r1.json()["id"]
    assert r2_new.json()["codi_qr_id"] != r1.json()["codi_qr_id"]


def test_woocommerce_optional_bearer_token() -> None:
    settings = Settings(
        pey_api_key="sk_test_dummy",
        pey_api_base_url="https://api.pey.mx",
        pey_webhook_secret="whsec_tok",
        gemini_api_key="",
        gemini_live_model="gemini-2.5-flash-native-audio-preview-12-2025",
        gemini_text_model="gemini-2.5-flash",
        aws_region="us-east-2",
        dynamodb_cobros_table="",
        dynamodb_citas_table="",
        woocommerce_api_token="secret-woo-bearer-123",
    )
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    unauth = client.post(
        "/cobros",
        json={"monto": 50.0, "concepto": "Pedido #5", "referencia": "WC-5-TOK"},
    )
    assert unauth.status_code == 401

    auth = client.post(
        "/cobros",
        json={"monto": 50.0, "concepto": "Pedido #5", "referencia": "WC-5-TOK"},
        headers={"Authorization": "Bearer secret-woo-bearer-123"},
    )
    assert auth.status_code == 200

    estado_unauth = client.get("/cobros/WC-5-TOK/estado")
    assert estado_unauth.status_code == 401

    estado_auth = client.get(
        "/cobros/WC-5-TOK/estado",
        headers={"Authorization": "Bearer secret-woo-bearer-123"},
    )
    assert estado_auth.status_code == 200


def test_woocommerce_plugin_zip_package_contents() -> None:
    zip_path = Path(__file__).resolve().parent.parent / "tienda.funifay.com" / "cobravoz-codi.zip"
    assert zip_path.exists()
    with zipfile.ZipFile(zip_path, "r") as zf:
        names = set(zf.namelist())
        assert {
            "cobravoz-codi/cobravoz-codi.php",
            "cobravoz-codi/assets/blocks.js",
            "cobravoz-codi/assets/checkout-es.js",
            "cobravoz-codi/assets/demo-direct.js",
            "cobravoz-codi/assets/storefront.css",
            "cobravoz-codi/assets/storefront.js",
            "cobravoz-codi/README.md",
        }.issubset(names)
        php_src = zf.read("cobravoz-codi/cobravoz-codi.php").decode("utf-8")
        assert "cart_checkout_blocks" in php_src
        assert "custom_order_tables" in php_src
        assert "meta_query" in php_src
        assert "WC_Gateway_Cobravoz_Codi_Blocks" in php_src
        assert "demo_prefill" in php_src
        assert "woocommerce_checkout_get_value" in php_src
        assert "cobravoz_demo_checkout" in php_src
        assert "cobravoz_codi_dispatch_ajax_estado" in php_src
        assert "cobravoz_codi_register_rest_webhook" in php_src
        assert "cobravoz_webhook_disabled" in php_src
        assert "_cobravoz_referencia_usada" in php_src
        assert "delete_meta_data( '_cobravoz_referencia' )" in php_src
        assert "monto_coincide" in php_src
        assert "esc_html__( 'Referencia:', 'cobravoz-codi' )" not in php_src
        es_src = zf.read("cobravoz-codi/assets/checkout-es.js").decode("utf-8")
        assert "Información de contacto" in es_src
        assert "Realizar pedido" in es_src
        assert "setBillingAddress" in es_src
        assert "wc-block-components-address-card__edit" in es_src
        direct_src = zf.read("cobravoz-codi/assets/demo-direct.js").decode("utf-8")
        assert "cobravoz_demo_checkout" in direct_src


def test_tienda_and_cobravoz_tables_are_isolated(monkeypatch) -> None:
    raw_key = b"iso_standard_webhooks_secret_32_"
    wh_secret = "whsec_" + base64.b64encode(raw_key).decode("ascii")
    settings = Settings(
        pey_api_key="sk_test_dummy",
        pey_api_base_url="https://api.pey.mx",
        pey_webhook_secret=wh_secret,
        gemini_api_key="",
        gemini_live_model="gemini-2.5-flash-native-audio-preview-12-2025",
        gemini_text_model="gemini-2.5-flash",
        aws_region="us-east-2",
        dynamodb_cobros_table="",
        dynamodb_citas_table="",
        dynamodb_tienda_cobros_table="",
        woocommerce_webhook_url="https://tienda.funifay.com/wp-json/cobravoz/v1/webhook",
        woocommerce_webhook_secret="woo_secret_iso",
    )
    repo = CobroRepository(settings, force_memory=True)
    app = create_app(
        settings=settings,
        repo=repo,
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    relays: list[dict[str, object]] = []

    async def _fake_post_woo_webhook(url: str, payload: dict[str, str], headers: dict[str, str]):
        relays.append({"url": url, "json": payload, "headers": headers})
        return httpx.Response(200, json={"ok": True})

    monkeypatch.setattr("app.routes.webhooks._post_woo_webhook", _fake_post_woo_webhook)

    def _signed_headers(raw_body: bytes, msg_id: str) -> dict[str, str]:
        wh_ts = "1790724820"
        sig_b64 = base64.b64encode(
            hmac.new(raw_key, f"{msg_id}.{wh_ts}.".encode("utf-8") + raw_body, hashlib.sha256).digest()
        ).decode("ascii")
        return {
            "webhook-id": msg_id,
            "webhook-timestamp": wh_ts,
            "webhook-signature": f"v1,{sig_b64}",
            "Content-Type": "application/json",
        }

    # 1. Store order created via POST /cobros stays out of CobraVoz endpoints
    woo_resp = client.post(
        "/cobros",
        json={"monto": 0.01, "concepto": "Pedido #99", "referencia": "WC-99-ISO"},
    )
    assert woo_resp.status_code == 200
    woo_qr_id = woo_resp.json()["codi_qr_id"]

    assert client.get("/api/cobros").json() == []
    resumen_before = client.get("/api/resumen-dia").json()
    assert resumen_before["conteo_pendientes"] == 0
    assert resumen_before["conteo_pagados"] == 0

    # 2. Paying store QR hits source=="tienda", relays to WooCommerce, keeps CobraVoz summary untouched
    woo_wh_body = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "codiQrId": woo_qr_id,
            "transactionId": "TXN-TIENDA-1",
            "datePaid": 1790724825,
        }
    ).encode("utf-8")
    wh_tienda = client.post("/webhooks/pey", content=woo_wh_body, headers=_signed_headers(woo_wh_body, "msg_iso_1"))
    assert wh_tienda.status_code == 200
    assert wh_tienda.json()["source"] == "tienda"
    assert wh_tienda.json()["newly_paid"] is True
    assert client.get("/cobros/WC-99-ISO/estado").json()["estado"] == "pagado"
    assert client.get("/api/resumen-dia").json()["conteo_pagados"] == 0
    assert len(relays) == 1

    # 3. CobraVoz charge created & paid hits source=="cobravoz", updates salon summary, no WooCommerce relay
    salon_resp = client.post("/api/cobros/texto", json={"text": "Cobra $250 a Sofía por corte"})
    assert salon_resp.status_code == 200
    salon_qr_id = salon_resp.json()["codi_qr_id"]

    salon_wh_body = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "codiQrId": salon_qr_id,
            "transactionId": "TXN-SALON-1",
            "datePaid": 1790724830,
        }
    ).encode("utf-8")
    wh_salon = client.post("/webhooks/pey", content=salon_wh_body, headers=_signed_headers(salon_wh_body, "msg_iso_2"))
    assert wh_salon.status_code == 200
    assert wh_salon.json()["source"] == "cobravoz"
    assert wh_salon.json()["newly_paid"] is True

    resumen_after = client.get("/api/resumen-dia").json()
    assert resumen_after["conteo_pagados"] == 1
    assert resumen_after["total_pagado"] == 250.0
    assert len(relays) == 1


def test_adelanto_cobro_auto_links_recent_cita_and_confirms_on_webhook() -> None:
    raw_key = b"adelanto_link_wh_secret_32_bytes"
    wh_secret = "whsec_" + base64.b64encode(raw_key).decode("ascii")
    settings = _test_settings(webhook_secret=wh_secret)
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    cita_resp = client.post(
        "/api/citas",
        json={"cliente": "Liliana", "servicio": "Peinado", "fecha_hora": "Viernes 5pm"},
    )
    assert cita_resp.status_code == 200
    cita_data = cita_resp.json()["cita"]
    cita_id = cita_data["id"]
    assert cita_data["estado"] == "agendada"

    cobro_resp = client.post(
        "/api/cobros",
        json={
            "amount": 0.5,
            "concept": "Adelanto cita",
            "cliente": "Liliana",
            "categoria": "Peinados",
            "tipo": "adelanto",
        },
    )
    assert cobro_resp.status_code == 200
    cobro = cobro_resp.json()
    assert cobro["cita_id"] == cita_id

    citas_mid = client.get("/api/citas").json()
    assert citas_mid[0]["cobro_id"] == cobro["id"]
    assert citas_mid[0]["codi_qr_id"] == cobro["codi_qr_id"]
    assert citas_mid[0]["adelanto_monto"] == 0.5
    assert citas_mid[0]["estado"] == "pendiente_adelanto"

    raw_body = json.dumps(
        {
            "type": "codi.qr.payment_received",
            "codiQrId": cobro["codi_qr_id"],
            "transactionId": "TXN-LILIANA-1",
            "datePaid": 1790724900,
        }
    ).encode("utf-8")
    wh_id = "msg_adelanto_link_1"
    wh_ts = "1790724905"
    sig_b64 = base64.b64encode(
        hmac.new(raw_key, f"{wh_id}.{wh_ts}.".encode("utf-8") + raw_body, hashlib.sha256).digest()
    ).decode("ascii")
    wh_resp = client.post(
        "/webhooks/pey",
        content=raw_body,
        headers={
            "webhook-id": wh_id,
            "webhook-timestamp": wh_ts,
            "webhook-signature": f"v1,{sig_b64}",
            "Content-Type": "application/json",
        },
    )
    assert wh_resp.status_code == 200
    assert wh_resp.json()["newly_paid"] is True

    citas_after = client.get("/api/citas").json()
    assert citas_after[0]["estado"] == "confirmada"
    assert citas_after[0]["adelanto_pagado"] is True
    assert citas_after[0]["adelanto_monto"] == 0.5


def test_resumen_dia_supports_dia_semana_mes_periods(monkeypatch) -> None:
    settings = _test_settings()
    repo = CobroRepository(settings, force_memory=True)
    monkeypatch.setattr("app.services.db._today_prefix", lambda: "2026-12-14")

    samples = [
        ("c-hoy", "qr-p1", 100.0, "2026-12-14T18:00:00+00:00"),
        ("c-sem", "qr-p2", 200.0, "2026-12-11T18:00:00+00:00"),
        ("c-mes", "qr-p3", 300.0, "2026-12-04T18:00:00+00:00"),
        ("c-nov", "qr-p4", 500.0, "2026-11-28T18:00:00+00:00"),
    ]
    for cid, qrid, amt, ts in samples:
        repo.create_cobro(
            CobroRecord(
                id=cid,
                codi_qr_id=qrid,
                num_ref="12345",
                amount=amt,
                concept="Servicio",
                cliente="Ana",
                categoria="Cortes",
                tipo="servicio",
                estado="pagado",
                created_at=ts,
            )
        )

    app = create_app(
        settings=settings,
        repo=repo,
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    r_dia = client.get("/api/resumen-dia?periodo=dia").json()
    r_sem = client.get("/api/resumen-dia?periodo=semana").json()
    r_mes = client.get("/api/resumen-dia?periodo=mes").json()

    assert r_dia["total_pagado"] == 100.0
    assert r_dia["fecha"] == "2026-12-14"
    assert r_sem["total_pagado"] == 300.0
    assert "7 días" in r_sem["fecha"]
    assert r_mes["total_pagado"] == 600.0
    assert r_mes["fecha"] == "Diciembre 2026"


def test_normalize_cita_fecha_formats_day_month_year_and_time() -> None:
    from datetime import datetime, timedelta, timezone
    from app.services.parser import normalize_cita_fecha

    ref = datetime(2026, 12, 14, 14, 0, tzinfo=timezone(timedelta(hours=-6)))
    assert (
        normalize_cita_fecha("viernes a las 5 de la tarde", now_mx=ref)
        == "Viernes 18 de diciembre 2026 · 5:00 pm"
    )
    assert (
        normalize_cita_fecha("mañana a las 11am", now_mx=ref)
        == "Martes 15 de diciembre 2026 · 11:00 am"
    )
    assert (
        normalize_cita_fecha("18 de diciembre 2026 5:00 pm", now_mx=ref)
        == "Viernes 18 de diciembre 2026 · 5:00 pm"
    )
    assert normalize_cita_fecha("Por confirmar", now_mx=ref) == "Por confirmar"


def test_cita_slot_conflict_guardrail_and_reschedule() -> None:
    settings = _test_settings()
    app = create_app(
        settings=settings,
        repo=CobroRepository(settings, force_memory=True),
        pey_client=PeyClient(settings, transport=_mock_pey_transport()),
    )
    client = TestClient(app)

    c1 = client.post(
        "/api/citas",
        json={
            "cliente": "Liliana",
            "servicio": "Peinado",
            "fecha_hora": "18 de diciembre 2026 5:00 pm",
        },
    )
    assert c1.status_code == 200
    c1_id = c1.json()["cita"]["id"]

    # Same slot must be blocked with 409 CITA_SLOT_CONFLICT
    dup = client.post(
        "/api/citas",
        json={
            "cliente": "María",
            "servicio": "Corte",
            "fecha_hora": "18 de diciembre 2026 5:00 pm",
        },
    )
    assert dup.status_code == 409
    assert dup.json()["detail"]["error_type"] == "CITA_SLOT_CONFLICT"

    # Different slot succeeds
    c2 = client.post(
        "/api/citas",
        json={
            "cliente": "María",
            "servicio": "Corte",
            "fecha_hora": "19 de diciembre 2026 11:00 am",
        },
    )
    assert c2.status_code == 200
    c2_id = c2.json()["cita"]["id"]

    # Rescheduling c2 onto c1's slot is blocked (409)
    bad_edit = client.post(
        f"/api/citas/{c2_id}/fecha",
        json={"fecha_hora": "18 de diciembre 2026 5:00 pm"},
    )
    assert bad_edit.status_code == 409

    # Rescheduling c2 to a free slot succeeds and normalizes date
    ok_edit = client.post(
        f"/api/citas/{c2_id}/fecha",
        json={"fecha_hora": "20 de diciembre 2026 3:00 pm"},
    )
    assert ok_edit.status_code == 200
    assert ok_edit.json()["fecha_hora"] == "Domingo 20 de diciembre 2026 · 3:00 pm"

    # Cancelling c1 frees its slot so a new cita can book it
    assert client.post(f"/api/citas/{c1_id}/estado", json={"estado": "cancelada"}).status_code == 200
    rebook = client.post(
        "/api/citas",
        json={
            "cliente": "Sofía",
            "servicio": "Tinte",
            "fecha_hora": "18 de diciembre 2026 5:00 pm",
        },
    )
    assert rebook.status_code == 200
