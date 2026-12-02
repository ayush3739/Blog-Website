from functools import wraps
from flask import abort
from flask_bootstrap import Bootstrap5
from flask_ckeditor import CKEditor
from flask_gravatar import Gravatar
from flask_limiter import Limiter
from flask_limiter.util import get_remote_address
from flask_login import LoginManager, current_user
from flask_migrate import Migrate
from flask_sqlalchemy import SQLAlchemy
from sqlalchemy.orm import DeclarativeBase

from config import get_redis_storage_uri


class Base(DeclarativeBase):
    pass


db = SQLAlchemy(model_class=Base)
ckeditor = CKEditor()
bootstrap = Bootstrap5()
login_manager = LoginManager()
migrate = Migrate()
limiter = Limiter(
    key_func=get_remote_address,
    default_limits=["60 per minute"],
    storage_uri=get_redis_storage_uri(),
)
gravatar = Gravatar(
    size=100,
    rating='g',
    default='retro',
    force_default=False,
    force_lower=False,
    use_ssl=True,
    base_url=None,
)


def init_extensions(app) -> None:
    """Bind all Flask extensions to the application instance."""
    ckeditor.init_app(app)
    bootstrap.init_app(app)
    login_manager.init_app(app)
    limiter.init_app(app)
    db.init_app(app)
    migrate.init_app(app, db)
    gravatar.init_app(app)


@login_manager.user_loader
def load_user(user_id):
    from models.user import User
    try:
        return db.session.get(User, int(user_id))
    except Exception:
        return None


def admin_only(f):
    @wraps(f)
    def decorated_function(*args, **kwargs):
        if not current_user.is_authenticated or not getattr(current_user, "is_admin", False):
            return abort(403)
        return f(*args, **kwargs)
    return decorated_function
