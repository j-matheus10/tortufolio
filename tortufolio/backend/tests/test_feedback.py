"""RS-15: formulario de feedback. Por endpoint: camino feliz, permisos y errores principales."""
import asyncio
import uuid
from datetime import timedelta

from sqlalchemy import func, select, update

from app.core.database import async_session
from app.models import AuditoriaLog, Feedback

MENSAJE = "Sería útil poder ordenar los documentos."


async def _enviar(client, usuario, mensaje=MENSAJE):
    return await client.post("/feedback", json={"mensaje": mensaje}, headers=usuario.headers)


# --- POST /feedback ---

async def test_cualquier_rol_envia_y_queda_a_su_nombre(client, escenario):
    for usuario in (escenario.ti, escenario.dit, escenario.a):
        r = await _enviar(client, usuario, f"   {MENSAJE}   ")
        assert r.status_code == 201, r.text
        assert r.json()["mensaje"] == MENSAJE                      # sin los espacios de los extremos
        assert set(r.json()) == {"id", "mensaje", "created_at"}
        async with async_session() as db:
            fila = await db.get(Feedback, uuid.UUID(r.json()["id"]))
        assert fila.enviado_por == usuario.id and fila.revisado_en is None


async def test_el_cliente_no_puede_firmar_como_otro(client, escenario):
    r = await client.post(
        "/feedback", json={"mensaje": MENSAJE, "enviado_por": str(escenario.ti.id)}, headers=escenario.a.headers
    )
    assert r.status_code == 201
    async with async_session() as db:
        fila = await db.get(Feedback, uuid.UUID(r.json()["id"]))
    assert fila.enviado_por == escenario.a.id


async def test_enviar_sin_sesion_401(client):
    assert (await client.post("/feedback", json={"mensaje": MENSAJE})).status_code == 401


async def test_limites_del_mensaje(client, escenario):
    for mensaje in ("", "123456789", "   123456789   ", "x" * 2001, "mensaje con \x00 nulo"):
        assert (await _enviar(client, escenario.a, mensaje)).status_code == 422, repr(mensaje[:20])
    assert (await client.post("/feedback", json={}, headers=escenario.a.headers)).status_code == 422
    for mensaje in ("x" * 10, "x" * 2000):                          # los bordes sí se aceptan
        assert (await _enviar(client, escenario.a, mensaje)).status_code == 201


async def test_sexto_envio_en_una_hora_429(client, escenario):
    for _ in range(5):
        assert (await _enviar(client, escenario.a)).status_code == 201
    assert (await _enviar(client, escenario.a)).status_code == 429
    assert (await _enviar(client, escenario.c)).status_code == 201  # el límite es por usuario
    async with async_session() as db:
        total = (await db.execute(
            select(func.count()).select_from(Feedback).where(Feedback.enviado_por == escenario.a.id)
        )).scalar_one()
    assert total == 5                                               # el rechazado no se guardó


async def test_el_limite_resiste_envios_simultaneos(client, escenario):
    # Primero se abren varias conexiones a la base. Si se abren durante el envío, las peticiones llegan
    # escalonadas y el test podría pasar aunque faltara el bloqueo.
    await asyncio.gather(*[client.get("/health/db") for _ in range(15)])
    respuestas = await asyncio.gather(*[_enviar(client, escenario.a) for _ in range(30)])
    codigos = [r.status_code for r in respuestas]
    assert codigos.count(201) == 5 and codigos.count(429) == 25


async def test_el_limite_se_libera_despues_de_una_hora(client, escenario):
    for _ in range(5):
        await _enviar(client, escenario.a)
    # En vez de esperar, se envejecen las filas en la base.
    for antiguedad, esperado in ((timedelta(minutes=59), 429), (timedelta(minutes=61), 201)):
        async with async_session() as db:
            await db.execute(update(Feedback).values(created_at=func.now() - antiguedad))
            await db.commit()
        assert (await _enviar(client, escenario.a)).status_code == esperado


# --- GET /feedback ---

async def test_ti_lista_con_autor_del_mas_nuevo_al_mas_antiguo(client, escenario):
    await _enviar(client, escenario.a, "primer mensaje enviado")
    await _enviar(client, escenario.dit, "segundo mensaje enviado")
    r = await client.get("/feedback", headers=escenario.ti.headers)
    assert r.status_code == 200
    assert [f["mensaje"] for f in r.json()] == ["segundo mensaje enviado", "primer mensaje enviado"]
    primero = r.json()[1]
    assert primero["autor_nombre"] == "activo" and primero["autor_email"] == escenario.a.email
    assert primero["enviado_por"] == str(escenario.a.id)
    assert primero["revisado_en"] is None and primero["revisado_por"] is None


async def test_filtro_por_revisado(client, escenario):
    visto = (await _enviar(client, escenario.a, "este ya se revisó")).json()["id"]
    pendiente = (await _enviar(client, escenario.a, "este sigue pendiente")).json()["id"]
    await client.post(f"/feedback/{visto}/revisar", headers=escenario.ti.headers)

    async def ids(consulta):
        return {f["id"] for f in (await client.get(f"/feedback{consulta}", headers=escenario.ti.headers)).json()}

    assert await ids("?revisado=true") == {visto}
    assert await ids("?revisado=false") == {pendiente}
    assert await ids("") == {visto, pendiente}


async def test_solo_ti_lista(client, escenario):
    await _enviar(client, escenario.a)
    for usuario in (escenario.dit, escenario.a):                    # ni siquiera el autor
        assert (await client.get("/feedback", headers=usuario.headers)).status_code == 403
    assert (await client.get("/feedback")).status_code == 401


# --- POST /feedback/{id}/revisar ---

async def test_ti_marca_revisado_una_sola_vez(client, escenario):
    fid = (await _enviar(client, escenario.a)).json()["id"]
    r = await client.post(f"/feedback/{fid}/revisar", headers=escenario.ti.headers)
    assert r.status_code == 200, r.text
    assert r.json()["revisado_en"] is not None
    assert r.json()["revisado_por"] == str(escenario.ti.id)
    assert r.json()["autor_email"] == escenario.a.email

    otra = await client.post(f"/feedback/{fid}/revisar", headers=escenario.ti.headers)
    assert otra.status_code == 409


async def test_revisar_permisos_y_404(client, escenario):
    fid = (await _enviar(client, escenario.a)).json()["id"]
    for usuario in (escenario.dit, escenario.a):
        assert (await client.post(f"/feedback/{fid}/revisar", headers=usuario.headers)).status_code == 403
    r = await client.post(f"/feedback/{uuid.uuid4()}/revisar", headers=escenario.ti.headers)
    assert r.status_code == 404


async def test_el_feedback_no_aparece_en_la_auditoria(client, escenario):
    fid = (await _enviar(client, escenario.a)).json()["id"]
    async with async_session() as db:
        contar = select(func.count()).select_from(AuditoriaLog)
        antes = (await db.execute(contar)).scalar_one()
    await client.post(f"/feedback/{fid}/revisar", headers=escenario.ti.headers)
    async with async_session() as db:
        assert (await db.execute(contar)).scalar_one() == antes
