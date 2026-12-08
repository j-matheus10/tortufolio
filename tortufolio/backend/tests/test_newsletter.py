"""Tests de la newsletter (RS-06 a RS-08): camino feliz, permisos y errores principales.
Ningún test envía correo de verdad: correo.enviar se reemplaza por un buzón en memoria."""
import smtplib
import uuid

import pytest

from app.core.config import settings
from app.core.enums import RolUsuario
from app.services import correo
from app.services import newsletter as envios

DATOS = {"asunto": "Convocatoria año 2027", "cuerpo": "Cierra el viernes."}


@pytest.fixture
def buzon(monkeypatch):
    """Guarda lo "enviado". Las direcciones que se pongan en buzon.fallan lanzan un error."""

    class Buzon(list):
        fallan: set = set()

    caja = Buzon()
    caja.fallan = set()

    def enviar(destinatario, asunto, cuerpo):
        if destinatario in caja.fallan:
            raise smtplib.SMTPRecipientsRefused({destinatario: (550, b"no existe")})
        caja.append((destinatario, asunto, cuerpo))

    monkeypatch.setattr(correo, "enviar", enviar)
    return caja


async def enviar(client, usuario, **extra):
    return await client.post("/newsletters", json={**DATOS, **extra}, headers=usuario.headers)


async def ver(client, usuario, nid) -> dict:
    r = await client.get(f"/newsletters/{nid}", headers=usuario.headers)
    assert r.status_code == 200, r.text
    return r.json()


@pytest.mark.parametrize("incluir_dit", [False, True])
async def test_enviar_a_investigadores_y_opcionalmente_dit(client, escenario, crear_usuario, buzon, incluir_dit):
    await crear_usuario(RolUsuario.alto, "desactivado", activo=False)
    esperados = {escenario.a.email, escenario.b.email, escenario.c.email}
    if incluir_dit:
        esperados.add(escenario.dit.email)                     # TI nunca

    previa = await client.get("/newsletters/destinatarios", params={"incluir_dit": incluir_dit},
                              headers=escenario.dit.headers)
    assert {d["email"] for d in previa.json()} == esperados
    assert buzon == []                                         # la vista previa no envía

    r = await enviar(client, escenario.dit, incluir_dit=incluir_dit)
    assert r.status_code == 202, r.text
    assert r.json()["pendientes"] == len(esperados) and r.json()["en_curso"] is True
    assert sorted(buzon) == sorted((e, DATOS["asunto"], DATOS["cuerpo"]) for e in esperados)

    final = await ver(client, escenario.ti, r.json()["id"])
    assert (final["enviados"], final["pendientes"], final["en_curso"]) == (len(esperados), 0, False)
    assert all(d["enviado_en"] for d in final["destinatarios"])


async def test_un_fallo_no_detiene_al_resto_y_se_puede_reintentar(client, escenario, buzon):
    buzon.fallan.add(escenario.b.email)
    nid = (await enviar(client, escenario.dit)).json()["id"]
    detalle = await ver(client, escenario.dit, nid)
    assert (detalle["total"], detalle["enviados"], detalle["fallidos"]) == (3, 2, 1)
    (fallido,) = [d for d in detalle["destinatarios"] if d["estado"] == "fallido"]
    assert fallido["email"] == escenario.b.email and "no existe" in fallido["error"]

    buzon.clear()
    buzon.fallan.clear()
    r = await client.post(f"/newsletters/{nid}/reintentar", headers=escenario.dit.headers)
    assert r.status_code == 202, r.text
    assert [m[0] for m in buzon] == [escenario.b.email]        # solo a quien le faltaba
    detalle = await ver(client, escenario.dit, nid)
    assert (detalle["enviados"], detalle["fallidos"]) == (3, 0)
    assert all(d["error"] is None for d in detalle["destinatarios"])

    r = await client.post(f"/newsletters/{nid}/reintentar", headers=escenario.dit.headers)
    assert r.status_code == 409                                # ya les llegó a todos


async def test_no_se_reintenta_un_envio_en_curso(client, escenario, buzon):
    buzon.fallan.add(escenario.a.email)
    nid = (await enviar(client, escenario.dit)).json()["id"]
    envios.en_curso.add(uuid.UUID(nid))
    try:
        r = await client.post(f"/newsletters/{nid}/reintentar", headers=escenario.dit.headers)
        assert r.status_code == 409 and "en curso" in r.json()["detail"]
    finally:
        envios.en_curso.clear()


async def test_historial(client, escenario, buzon):
    await enviar(client, escenario.dit, asunto="primero")
    buzon.fallan.add(escenario.a.email)
    await enviar(client, escenario.ti, asunto="segundo")
    r = await client.get("/newsletters", headers=escenario.dit.headers)
    assert [(n["asunto"], n["enviados"], n["fallidos"]) for n in r.json()] == [("segundo", 2, 1), ("primero", 3, 0)]


async def test_el_investigador_no_accede(client, escenario, buzon):
    nid = uuid.uuid4()
    for r in [
        await enviar(client, escenario.a),
        await client.get("/newsletters", headers=escenario.a.headers),
        await client.get("/newsletters/destinatarios", headers=escenario.a.headers),
        await client.get(f"/newsletters/{nid}", headers=escenario.a.headers),
        await client.post(f"/newsletters/{nid}/reintentar", headers=escenario.a.headers),
    ]:
        assert r.status_code == 403
    assert buzon == []


@pytest.mark.parametrize("extra", [
    {"asunto": "  "}, {"asunto": "x" * 151}, {"asunto": "hola\r\nBcc: otro@x.cl"},
    {"cuerpo": ""}, {"cuerpo": "x" * 10_001},
])
async def test_datos_invalidos_son_422(client, escenario, buzon, extra):
    assert (await enviar(client, escenario.dit, **extra)).status_code == 422
    assert buzon == []


async def test_sin_destinatarios_es_409_y_inexistente_404(client, crear_usuario, buzon):
    dit = await crear_usuario(RolUsuario.medio, "sola")
    assert (await enviar(client, dit)).status_code == 409
    assert (await client.get("/newsletters", headers=dit.headers)).json() == []
    assert (await client.get(f"/newsletters/{uuid.uuid4()}", headers=dit.headers)).status_code == 404


@pytest.mark.parametrize("seguro", [False, True])
def test_correo_arma_el_mensaje(monkeypatch, seguro):
    """Se reemplaza el cliente SMTP por uno falso que anota lo que le piden."""
    pasos = []

    class SMTPFalso:
        def __init__(self, host, port, timeout):
            pasos.append(("conectar", host, port))

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pasos.append(("cerrar",))

        def starttls(self):
            pasos.append(("starttls",))

        def login(self, usuario, clave):
            pasos.append(("login", usuario))

        def send_message(self, mensaje):
            pasos.append(("enviar", mensaje["To"], mensaje["Subject"], mensaje.get_content()))

    monkeypatch.setattr(smtplib, "SMTP", SMTPFalso)
    monkeypatch.setattr(settings, "SMTP_STARTTLS", seguro)
    monkeypatch.setattr(settings, "SMTP_USER", "usuario" if seguro else "")
    correo.enviar("ana@uahurtado.cl", "Año", "Señal")

    medio = [("starttls",), ("login", "usuario")] if seguro else []
    assert pasos == [("conectar", settings.SMTP_HOST, settings.SMTP_PORT), *medio,
                     ("enviar", "ana@uahurtado.cl", "Año", "Señal\n"), ("cerrar",)]
