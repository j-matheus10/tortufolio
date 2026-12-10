"""Tests del dashboard "línea de tiempo" (RS-11).

Casi todos fijan "hoy" en HOY (fixture hoy_fijo): así el resultado no depende del día en que corras los tests.
"""
import uuid
from datetime import date, datetime, timedelta, timezone

import pytest

from app.core.enums import EstadoProyecto
from app.routers import dashboard

HOY = date(2026, 6, 15)
AYER = HOY - timedelta(days=1)
MANANA = HOY + timedelta(days=1)
FASES = ("pasado", "actual", "futuro")


@pytest.fixture
def hoy_fijo(monkeypatch):
    monkeypatch.setattr(dashboard, "hoy_chile", lambda: HOY)


@pytest.fixture
def crear(client, escenario):
    """Crea un proyecto por la API (como DIT) y opcionalmente lo cierra. Devuelve su id."""

    async def _crear(nombre, inicio=None, termino=None, cerrado=False) -> str:
        datos = {"name": nombre, "start_date": inicio and str(inicio), "end_date": termino and str(termino)}
        r = await client.post("/proyectos", json=datos, headers=escenario.dit.headers)
        assert r.status_code == 201, r.text
        pid = r.json()["id"]
        if cerrado:
            r = await client.patch(f"/proyectos/{pid}", json={"status": "cerrado"}, headers=escenario.dit.headers)
            assert r.status_code == 200, r.text
        return pid

    return _crear


async def linea(client, usuario, **filtros) -> dict:
    r = await client.get("/dashboard/timeline", params=filtros, headers=usuario.headers)
    assert r.status_code == 200, r.text
    return r.json()


def nombres(respuesta: dict, fase: str) -> list[str]:
    return [p["name"] for p in respuesta[fase]]


def todos(respuesta: dict) -> set[str]:
    return {p["name"] for fase in FASES for p in respuesta[fase]}


# --- "Hoy" en Chile ---

@pytest.mark.parametrize("instante, esperado", [
    # verano chileno (UTC-3): a las 02:00 UTC del día 8 en Chile todavía es el día 7
    (datetime(2026, 12, 8, 2, 0, tzinfo=timezone.utc), date(2026, 12, 7)),
    (datetime(2026, 12, 8, 3, 0, tzinfo=timezone.utc), date(2026, 12, 8)),
    # invierno chileno (UTC-4): el cambio de día ocurre una hora más tarde
    (datetime(2026, 6, 15, 3, 30, tzinfo=timezone.utc), date(2026, 6, 14)),
    (datetime(2026, 6, 15, 4, 0, tzinfo=timezone.utc), date(2026, 6, 15)),
])
def test_hoy_se_calcula_en_hora_de_chile(instante, esperado):
    assert dashboard.hoy_chile(instante) == esperado


def test_hoy_sin_argumento_usa_el_reloj_actual():
    antes = dashboard.hoy_chile(datetime.now(timezone.utc))
    resultado = dashboard.hoy_chile()
    despues = dashboard.hoy_chile(datetime.now(timezone.utc))
    assert antes <= resultado <= despues


# --- Clasificación en fases ---

@pytest.mark.parametrize("inicio, termino, cerrado, fase, atrasado", [
    (None, None, False, "actual", False),
    (HOY, None, False, "actual", False),          # empieza hoy: ya es actual
    (MANANA, None, False, "futuro", False),
    (AYER, MANANA, False, "actual", False),
    (AYER, HOY, False, "actual", False),          # vence hoy: todavía no está atrasado
    (None, AYER, False, "actual", True),          # venció ayer
    (None, MANANA, False, "actual", False),
    (AYER, AYER, True, "pasado", False),          # cerrado nunca está atrasado
    (MANANA, None, True, "pasado", False),        # cerrado manda sobre las fechas
    (None, None, True, "pasado", False),
])
async def test_fase_y_atraso(client, escenario, crear, hoy_fijo, inicio, termino, cerrado, fase, atrasado):
    pid = await crear("caso", inicio, termino, cerrado)
    respuesta = await linea(client, escenario.dit)

    encontrados = [(f, p) for f in FASES for p in respuesta[f] if p["id"] == pid]
    assert len(encontrados) == 1                  # está en una fase y solo en una
    assert encontrados[0][0] == fase
    assert encontrados[0][1]["atrasado"] is atrasado


async def test_forma_de_la_respuesta_y_totales(client, escenario, crear, hoy_fijo):
    pid = await crear("Futuro", MANANA, MANANA)
    await crear("Cerrado", cerrado=True)
    respuesta = await linea(client, escenario.dit)

    assert set(respuesta) == {"pasado", "actual", "futuro", "totales"}
    # "Proyecto de prueba" (del escenario, sin fechas) es el actual
    assert respuesta["totales"] == {"pasado": 1, "actual": 1, "futuro": 1}
    assert respuesta["futuro"][0] == {
        "id": pid, "name": "Futuro", "start_date": str(MANANA), "end_date": str(MANANA),
        "status": "activo", "estado_documentacion": "sin_iniciar", "atrasado": False,
        "porcentaje_avance": None,
    }


async def test_sin_proyectos_las_listas_vienen_vacias(client, crear_usuario):
    from app.core.enums import RolUsuario

    usuario = await crear_usuario(RolUsuario.alto, "nuevo")
    assert await linea(client, usuario) == {
        "pasado": [], "actual": [], "futuro": [], "totales": {"pasado": 0, "actual": 0, "futuro": 0},
    }


# --- Orden dentro de cada fase ---

async def test_orden_de_cada_fase(client, escenario, crear, hoy_fijo):
    d = timedelta(days=1)
    await crear("pas-viejo", termino=HOY - 30 * d, cerrado=True)
    await crear("pas-sin-fecha", cerrado=True)
    await crear("pas-reciente", termino=HOY - 2 * d, cerrado=True)
    await crear("act-lejano", termino=HOY + 30 * d)
    await crear("act-atrasado", termino=HOY - 5 * d)
    await crear("act-cercano", termino=HOY + 2 * d)
    await crear("fut-lejano", inicio=HOY + 30 * d)
    await crear("fut-cercano", inicio=HOY + 2 * d)
    respuesta = await linea(client, escenario.dit)

    assert nombres(respuesta, "pasado") == ["pas-reciente", "pas-viejo", "pas-sin-fecha"]
    assert nombres(respuesta, "actual") == ["act-atrasado", "act-cercano", "act-lejano", "Proyecto de prueba"]
    assert nombres(respuesta, "futuro") == ["fut-cercano", "fut-lejano"]


async def test_empate_de_fecha_se_ordena_por_nombre_sin_importar_mayusculas(client, escenario, crear, hoy_fijo):
    for nombre in ("charlie", "Bravo", "alfa"):
        await crear(nombre, inicio=MANANA)
    assert nombres(await linea(client, escenario.dit), "futuro") == ["alfa", "Bravo", "charlie"]


# --- Visibilidad ---

async def test_sin_token_es_401(client, escenario):
    assert (await client.get("/dashboard/timeline")).status_code == 401
    assert (await client.get(f"/dashboard/timeline/{escenario.pid}/historial")).status_code == 401


@pytest.mark.parametrize("quien, esperados", [
    ("ti", {"Proyecto de prueba", "Sin miembros"}),
    ("dit", {"Proyecto de prueba", "Sin miembros"}),
    ("a", {"Proyecto de prueba"}),
    ("b", {"Proyecto de prueba"}),                 # retirado: participó, lo sigue viendo
    ("c", set()),
])
async def test_cada_rol_ve_lo_suyo(client, escenario, crear, quien, esperados):
    await crear("Sin miembros")
    assert todos(await linea(client, getattr(escenario, quien))) == esperados


@pytest.mark.parametrize("quien", ["ti", "dit", "a"])
async def test_archivados_nunca_aparecen(client, escenario, quien):
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)
    respuesta = await linea(client, getattr(escenario, quien))
    assert todos(respuesta) == set()
    assert respuesta["totales"] == {"pasado": 0, "actual": 0, "futuro": 0}


# --- Filtros ---

async def test_filtro_por_status(client, escenario, crear):
    await crear("Cerrado", cerrado=True)
    assert todos(await linea(client, escenario.dit, status="cerrado")) == {"Cerrado"}
    assert todos(await linea(client, escenario.dit, status="activo")) == {"Proyecto de prueba"}


async def test_filtro_por_estado_de_documentacion(client, escenario, crear):
    pid = await crear("En revision")
    await client.put(f"/proyectos/{pid}/estado-documentacion", json={"estado": "en_revision"},
                     headers=escenario.dit.headers)
    assert todos(await linea(client, escenario.dit, estado_documentacion="en_revision")) == {"En revision"}


async def test_los_filtros_no_amplian_lo_que_ve_el_investigador(client, escenario, crear):
    await crear("Ajeno cerrado", cerrado=True)
    assert todos(await linea(client, escenario.a, status="cerrado")) == set()


@pytest.mark.parametrize("filtros, esperados", [
    # Los proyectos del test (HOY = 15 jun): enero (cerrado), junio (activo), agosto (activo), abierto (sin fechas)
    ({"desde": "2026-01-31"}, {"enero", "junio", "agosto", "abierto"}),   # termina justo ese día: entra
    ({"desde": "2026-02-01"}, {"junio", "agosto", "abierto"}),
    ({"hasta": "2026-08-01"}, {"enero", "junio", "agosto", "abierto"}),   # empieza justo ese día: entra
    ({"hasta": "2026-07-31"}, {"enero", "junio", "abierto"}),
    ({"desde": "2026-06-20", "hasta": "2026-06-25"}, {"junio", "abierto"}),   # rango DENTRO del proyecto
    ({"desde": "2026-06-20", "hasta": "2026-06-20"}, {"junio", "abierto"}),   # un solo día
    ({"desde": "2027-01-01"}, {"abierto"}),
])
async def test_rango_de_fechas_por_cruce(client, escenario, crear, hoy_fijo, filtros, esperados):
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)   # fuera el del escenario
    await crear("enero", date(2026, 1, 1), date(2026, 1, 31), cerrado=True)
    await crear("junio", date(2026, 6, 1), date(2026, 6, 30))
    await crear("agosto", date(2026, 8, 1), date(2026, 8, 31))
    await crear("abierto")
    assert todos(await linea(client, escenario.dit, **filtros)) == esperados


@pytest.mark.parametrize("desde, entra", [
    (AYER, True),
    (HOY, True),          # el atrasado llega hasta hoy
    (MANANA, False),      # pero no más allá
])
async def test_un_atrasado_sigue_vigente_hasta_hoy(client, escenario, crear, hoy_fijo, desde, entra):
    await crear("atrasado", date(2026, 1, 1), date(2026, 2, 1))
    await crear("cerrado", date(2026, 1, 1), date(2026, 2, 1), cerrado=True)   # el cerrado no se estira
    vistos = todos(await linea(client, escenario.dit, desde=str(desde)))
    assert ("atrasado" in vistos) is entra
    assert "cerrado" not in vistos


@pytest.mark.parametrize("filtros", [
    {"desde": "2026-02-01", "hasta": "2026-01-01"},
    {"desde": "ayer"},
    {"status": "pausado"},
    {"estado_documentacion": "lista"},
])
async def test_filtros_invalidos_son_422(client, escenario, filtros):
    r = await client.get("/dashboard/timeline", params=filtros, headers=escenario.dit.headers)
    assert r.status_code == 422, r.text


# --- Historial de un proyecto ---

async def historial(client, usuario, pid, **params):
    return await client.get(f"/dashboard/timeline/{pid}/historial", params=params, headers=usuario.headers)


async def _tres_eventos(client, escenario) -> None:
    """El escenario ya generó proyecto.crear; se agregan una edición y un cambio de estado."""
    await client.patch(f"/proyectos/{escenario.pid}", json={"name": "Renombrado"}, headers=escenario.dit.headers)
    await client.put(f"/proyectos/{escenario.pid}/estado-documentacion", json={"estado": "aprobada"},
                     headers=escenario.ti.headers)


@pytest.mark.parametrize("quien", ["ti", "dit", "a", "b"])
async def test_historial_del_mas_reciente_al_mas_antiguo(client, escenario, quien):
    await _tres_eventos(client, escenario)
    r = await historial(client, getattr(escenario, quien), escenario.pid)
    assert r.status_code == 200, r.text
    assert [e["accion"] for e in r.json()] == [
        "proyecto.estado_documentacion", "proyecto.editar", "proyecto.crear",
    ]
    assert r.json()[1]["actor_nombre"] == "dit"
    assert r.json()[1]["cambios"] == {"name": ["Proyecto de prueba", "Renombrado"]}


async def test_historial_no_mezcla_proyectos(client, escenario, crear):
    otro = await crear("Otro")
    r = await historial(client, escenario.dit, otro)
    assert [(e["accion"], e["project_id"]) for e in r.json()] == [("proyecto.crear", otro)]


async def test_historial_paginado(client, escenario):
    await _tres_eventos(client, escenario)
    pagina = await historial(client, escenario.dit, escenario.pid, skip=1, limit=1)
    assert [e["accion"] for e in pagina.json()] == ["proyecto.editar"]
    assert (await historial(client, escenario.dit, escenario.pid, skip=3)).json() == []


@pytest.mark.parametrize("params", [{"skip": -1}, {"limit": 0}, {"limit": 201}])
async def test_historial_paginacion_invalida(client, escenario, params):
    assert (await historial(client, escenario.dit, escenario.pid, **params)).status_code == 422


async def test_historial_de_proyecto_ajeno_o_inexistente_es_404(client, escenario):
    assert (await historial(client, escenario.c, escenario.pid)).status_code == 404
    assert (await historial(client, escenario.dit, uuid.uuid4())).status_code == 404


async def test_historial_de_archivado_solo_para_gestores(client, escenario):
    await client.post(f"/proyectos/{escenario.pid}/archivar", headers=escenario.dit.headers)
    for gestor in (escenario.ti, escenario.dit):
        r = await historial(client, gestor, escenario.pid)
        assert r.status_code == 200
        assert r.json()[0]["accion"] == "proyecto.archivar"
    for investigador in (escenario.a, escenario.b):
        assert (await historial(client, investigador, escenario.pid)).status_code == 404
