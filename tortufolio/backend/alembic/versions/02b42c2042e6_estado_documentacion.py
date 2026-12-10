"""estado_documentacion

Revision ID: 02b42c2042e6
Revises: e5093c704711
Create Date: 2026-12-07 21:26:45.160017

"""
from typing import Sequence, Union
from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql

ESTADOS = ('sin_iniciar', 'en_progreso', 'en_revision', 'aprobada')
tipo_estado = postgresql.ENUM(*ESTADOS, name='estadodocumentacion', create_type=False)


# revision identifiers, used by Alembic.
revision: str = '02b42c2042e6'
down_revision: Union[str, None] = 'e5093c704711'
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

def upgrade() -> None:
    tipo_estado.create(op.get_bind(), checkfirst=True)   # crea el tipo en PostgreSQL
    op.add_column('projects', sa.Column('estado_documentacion', tipo_estado, server_default='sin_iniciar', nullable=False))


def downgrade() -> None:
    op.drop_column('projects', 'estado_documentacion')
    tipo_estado.drop(op.get_bind(), checkfirst=True)     # sin esto el tipo queda huérfano
