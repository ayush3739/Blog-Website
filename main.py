import os
from flask import Flask
from sqlalchemy.exc import SQLAlchemyError

from config import configure_app, get_instance_path
from extensions import db, init_extensions
from models import User, Category, Tag
from routes import register_routes
from utils import seed_categories_and_tags, ensure_user_username_column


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
            ensure_user_username_column(app, db, User)
            seed_categories_and_tags(app, db, Category, Tag)
        except SQLAlchemyError as e:
            app.logger.exception("Database initialization failed during startup: %s", e)

    register_routes(app)
    return app


app = create_app()


if __name__ == "__main__":
    app.run(debug=False)
