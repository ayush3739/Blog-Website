import os
from dotenv import load_dotenv

load_dotenv('.env')


def get_instance_path(app):
    """Return writable instance path for Vercel serverless or local dev."""
    if os.getenv('VERCEL'):
        return '/tmp'
    instance_path = app.instance_path
    os.makedirs(instance_path, exist_ok=True)
    return instance_path


def get_database_uri(instance_path: str) -> str:
    """Resolve database URI from environment variables with SQLite fallback."""
    sqlite_fallback = f"sqlite:///{instance_path}/posts.db"
    db_uri = (
        os.getenv("NEON_DATABASE_URL")
        or os.getenv("NEON_POSTGRES_URL")
        or os.getenv("POSTGRES_URL")
        or os.getenv("POSTGRES_PRISMA_URL")
        or os.getenv("DATABASE_URL")
        or sqlite_fallback
    )
    if db_uri.startswith("postgres://"):
        db_uri = db_uri.replace("postgres://", "postgresql://", 1)
    return db_uri


def get_redis_storage_uri() -> str:
    """Resolve Redis URI for Flask-Limiter with in-memory fallback."""
    return (
        os.getenv("REDIS_URL")
        or os.getenv("REDIS_KV_URL")
        or "memory://"
    )


def configure_app(app, instance_path: str) -> None:
    """Apply core Flask configuration settings."""
    app.config['SECRET_KEY'] = os.getenv('secret_key', 'fallback_secret')
    app.config['CKEDITOR_SERVE_LOCAL'] = True
    app.config['CKEDITOR_PKG_TYPE'] = 'standard'
    app.config['CKEDITOR_CONFIG'] = {'versionCheck': False}
    app.config['SESSION_COOKIE_SECURE'] = os.getenv('FLASK_ENV', 'development') == 'production'
    app.config['SESSION_COOKIE_SAMESITE'] = 'Lax'
    app.config['SESSION_COOKIE_HTTPONLY'] = True
    app.config['SQLALCHEMY_DATABASE_URI'] = get_database_uri(instance_path)
