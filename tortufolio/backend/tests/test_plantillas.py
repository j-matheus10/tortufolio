"""Tests de las plantillas en blanco (RS-17): camino feliz, permisos y errores principales."""
import uuid

import pytest

from tests.helpers import pdf


async def subir(client, usuario, nombre="Formulario", archivo="formulario.pdf", datos=None, **campos):
    return await client.post(
        "/plantillas",
        data={"nombre": nombre, **campos},
        files={"archivo": (archivo, pdf() if datos is None else datos, "application/octet-stream")},
        headers=usuario.headers,
    )


async def nueva(client, escenario, **kw) -> str:
    r = await subir(client, escenario.dit, **kw)
    assert r.status_code == 201, r.text
    return r.json()["id"]


async def post(client, usuario, pid, accion):
    return await client.post(f"/plantillas/{pid}/{accion}", headers=usuario.headers)


async def bajar(client, usuario, pid):
    return await client.get(f"/plantillas/{pid}/descargar", headers=usuario.headers)


async def nombres(client, usuario, ruta="/plantillas") -> list[str]:
    r = await client.get(ruta, headers=usuario.headers)
    assert r.status_code == 200, r.text
    return [p["nombre"] for p in r.json()]


async def test_subir_listar_y_descargar(client, escenario, almacenamiento):
    r = await subir(client, escenario.ti, nombre="  Carta  ", archivo="carta.pdf", descripcion="Para postular")
    assert r.status_code == 201, r.text
    cuerpo = r.json()
    assert (cuerpo["nombre"], cuerpo["descripcion"], cuerpo["filename"]) == ("Carta", "Para postular", "carta.pdf")
    assert "file_path" not in cuerpo
    assert len(list((almacenamiento / "plantillas").iterdir())) == 1
    await nueva(client, escenario, nombre="anexo")

    # "c" no participa en ningún proyecto y aun así ve y descarga
    assert await nombres(client, escenario.c) == ["anexo", "Carta"]
    r = await bajar(client, escenario.c, cuerpo["id"])
    assert r.status_code == 200 and r.content == pdf()
    assert 'filename="carta.pdf"' in r.headers["content-disposition"]


async def test_el_investigador_no_administra(client, escenario):
    pid = await nueva(client, escenario)
    assert (await subir(client, escenario.a)).status_code == 403
    assert (await post(client, escenario.a, pid, "archivar")).status_code == 403
    assert (await post(client, escenario.a, pid, "desarchivar")).status_code == 403
    assert (await client.get("/plantillas/archivadas", headers=escenario.a.headers)).status_code == 403
    assert (await client.get("/plantillas")).status_code == 401


async def test_archivar_y_desarchivar(client, escenario):
    pid = await nueva(client, escenario)
    assert (await post(client, escenario.dit, pid, "desarchivar")).status_code == 409
    assert (await post(client, escenario.dit, pid, "archivar")).status_code == 200
    assert (await post(client, escenario.dit, pid, "archivar")).status_code == 409

    assert await nombres(client, escenario.a) == []
    assert await nombres(client, escenario.dit, "/plantillas/archivadas") == ["Formulario"]
    assert (await bajar(client, escenario.a, pid)).status_code == 404
    assert (await bajar(client, escenario.dit, pid)).status_code == 200

    assert (await post(client, escenario.dit, pid, "desarchivar")).status_code == 200
    assert (await bajar(client, escenario.a, pid)).status_code == 200


@pytest.mark.parametrize("kw, codigo", [
    ({"nombre": "   "}, 422),
    ({"nombre": "x" * 151}, 422),
    ({"descripcion": "x" * 501}, 422),
    ({"archivo": "virus.exe"}, 415),
    ({"datos": b""}, 400),
    ({"datos": b"a" * (10 * 1024 * 1024 + 1)}, 413),
])
async def test_subidas_rechazadas(client, escenario, kw, codigo):
    r = await subir(client, escenario.dit, **kw)
    assert r.status_code == codigo, r.text
    assert await nombres(client, escenario.dit) == []


async def test_plantilla_inexistente_o_sin_archivo_es_404(client, escenario, almacenamiento):
    assert (await bajar(client, escenario.dit, uuid.uuid4())).status_code == 404
    pid = await nueva(client, escenario)
    next((almacenamiento / "plantillas").iterdir()).unlink()      # se borra el archivo del disco
    assert (await bajar(client, escenario.dit, pid)).status_code == 404


async def test_queda_auditado_sin_proyecto(client, escenario):
    pid = await nueva(client, escenario)
    await post(client, escenario.ti, pid, "archivar")
    await post(client, escenario.ti, pid, "desarchivar")
    r = await client.get("/auditoria", params={"entidad": "plantilla"}, headers=escenario.dit.headers)
    assert r.status_code == 200, r.text
    assert [e["accion"] for e in r.json()] == ["plantilla.desarchivar", "plantilla.archivar", "plantilla.subir"]
    assert all(e["project_id"] is None and e["entidad_id"] == pid for e in r.json())
