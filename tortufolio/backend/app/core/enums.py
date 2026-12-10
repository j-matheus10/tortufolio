import enum


class RolUsuario(str, enum.Enum):
    """
    Roles del sistema (RS-13).
    Str hace que el miembro se comporte como un string, asi que fastapi lo convierte a JSON sin trabajo extra, 
    en la BD se guarda el nombre no el valor.
    - bajo: gestiona usuarios y toda la plataforma
    - medio: gestiona proyectos y documentos (trabajadores DIT)
    - alto: ve proyectos asignados, recibe newsletter
    """
    bajo = "TI"
    medio = "miembro DIT"
    alto = "investigador"


class Facultad(str, enum.Enum):
    """
    Facultades válidas de la universidad.
    Mismo patrón.
    Los nombres (izquierda) son las claves internas de Python.
    Los valores (derecha) son lo que se guarda en la BD y se muestra en JSON.
    """
    ciencias_sociales = "Ciencias Sociales"
    economia_y_negocios = "Economia y Negocios"
    educacion = "Educación"
    filosofia_y_humanidades = "Filosofía y Humanidades"
    ingenieria = "Ingenieria"
    derecho = "Derecho"


class EstadoProyecto(str, enum.Enum):
    activo = "activo"
    cerrado = "cerrado"


class EstadoDocumentacion(str, enum.Enum):
    """
    Estado de la documentación de un proyecto (RS-16). Lo cambia a mano la DIT.
    Es distinto de EstadoProyecto: un proyecto puede estar 'cerrado' con su documentación todavía 'en_revision'.
    Aquí nombre y valor son iguales, así que en la BD y en el JSON se ve lo mismo.
    """
    sin_iniciar = "sin_iniciar"     # nadie ha empezado a reunir documentos
    en_progreso = "en_progreso"     # se están subiendo documentos
    en_revision = "en_revision"     # la DIT está revisando lo entregado
    aprobada = "aprobada"           # documentación completa y aceptada
