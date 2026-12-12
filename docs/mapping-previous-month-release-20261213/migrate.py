"""Run the committed migration with bounded MySQL metadata-lock waiting."""
from sqlalchemy.engine import make_url
from app.core.config import settings
from alembic.config import Config
from alembic import command
url=make_url(settings.DATABASE_URL)
if url.get_backend_name()=='mysql':settings.DATABASE_URL=url.update_query_dict({'init_command':'SET SESSION lock_wait_timeout=10'}).render_as_string(hide_password=False)
command.upgrade(Config('/app/alembic.ini'),'p91a1b2c3d4e5')
