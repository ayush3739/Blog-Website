import os
from flask import Flask
from flask_login import current_user
from sqlalchemy import func, inspect, text
from sqlalchemy.exc import SQLAlchemyError

from config import configure_app, get_instance_path
from extensions import db, init_extensions, limiter
from models import Category, Notification, Tag
from routes import register_routes
from utils import seed_categories_and_tags, format_community_text


def create_app() -> Flask:
    """Create and configure the Flask application."""
    if os.getenv('VERCEL'):
        app = Flask(__name__, instance_path='/tmp')
    else:
        app = Flask(__name__)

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
            db.session.commit()
            seed_categories_and_tags(app, db, Category, Tag)
        except SQLAlchemyError as e:
            app.logger.exception("Database initialization failed during startup: %s", e)

    app.jinja_env.filters["community_format"] = format_community_text

    @app.context_processor
    def inject_unread_notifications():
        if not current_user.is_authenticated:
            return {"unread_notification_count": 0}
        try:
            cnt = db.session.execute(
                db.select(func.count(Notification.id)).where(
                    Notification.user_id == current_user.id,
                    Notification.is_read.is_(False),
                )
            ).scalar_one()
            return {"unread_notification_count": int(cnt or 0)}
        except SQLAlchemyError:
            return {"unread_notification_count": 0}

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
