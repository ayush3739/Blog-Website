import os
from flask import Flask
from sqlalchemy import inspect, text
from sqlalchemy.exc import SQLAlchemyError
from werkzeug.middleware.proxy_fix import ProxyFix

from config import configure_app, get_instance_path
from extensions import db, init_extensions, limiter
from models import Category, Tag
from routes import register_routes
from utils import seed_categories_and_tags, format_community_text


def create_app() -> Flask:
    """Create and configure the Flask application."""
    app = Flask(__name__, instance_path='/tmp') if os.getenv('VERCEL') else Flask(__name__)
    app.wsgi_app = ProxyFix(app.wsgi_app, x_for=1, x_proto=1, x_host=1, x_prefix=1)

    instance_path = get_instance_path(app)
    configure_app(app, instance_path)
    init_extensions(app)

    with app.app_context():
        try:
            db.create_all()
            inspector = inspect(db.engine)
            blog_cols = {col["name"] for col in inspector.get_columns("blog_posts")}
            if "series_id" not in blog_cols:
                db.session.execute(text("ALTER TABLE blog_posts ADD COLUMN series_id INTEGER REFERENCES series(id)"))
            if "series_order" not in blog_cols:
                db.session.execute(text("ALTER TABLE blog_posts ADD COLUMN series_order INTEGER"))
            if "view_count" not in blog_cols:
                db.session.execute(text("ALTER TABLE blog_posts ADD COLUMN view_count INTEGER NOT NULL DEFAULT 0"))
            db.session.commit()
            seed_categories_and_tags(app, db, Category, Tag)
        except SQLAlchemyError as e:
            app.logger.exception("Database initialization failed during startup: %s", e)

    app.jinja_env.filters["community_format"] = format_community_text
    register_routes(app)

    @app.route("/health")
    @limiter.exempt
    def health_check():
        """Lightweight keep-alive endpoint without database queries."""
        return {"status": "ok"}, 200

    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=False)
