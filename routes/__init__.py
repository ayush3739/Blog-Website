from routes.auth import register_auth_routes
from routes.posts import register_post_routes
from routes.interactions import register_interaction_routes
from routes.pages import register_page_routes
from routes.community import register_community_routes
from routes.profile import register_profile_routes


def register_routes(app) -> None:
    """Register all application route modules."""
    register_auth_routes(app)
    register_post_routes(app)
    register_interaction_routes(app)
    register_page_routes(app)
    register_community_routes(app)
    register_profile_routes(app)
