import os
import re
import smtplib
import redis
from email.message import EmailMessage
import random
from sqlalchemy import inspect, text

blogpy_email = os.getenv("email")  # Your BlogPy email address
app_password = os.getenv("pass")   # App password for BlogPy email

# Vercel Upstash may expose REDIS_URL or REDIS_KV_URL.
_redis_url = (
    os.getenv("REDIS_URL") or
    os.getenv("REDIS_KV_URL") or
    "redis://localhost:6379/0"
)
redis_client = redis.from_url(_redis_url, decode_responses=True)



def generate_otp(email) -> int:
    """Generate a 5-digit OTP, store in Redis with 5 min TTL, and return it. Returns None if Redis error."""
    otp = str(random.randint(10000, 99999))
    try:
        redis_client.setex(f"otp:{email}", 300, otp)  # 300 seconds = 5 minutes
        return otp
    except redis.exceptions.ConnectionError as e:
        print(f"[Redis Error] Could not store OTP: {e}")
        return None

def verify_otp(email, user_otp):
    try:
        server_otp = redis_client.get(f"otp:{email}")
        if server_otp is None:
            return False
        if str(user_otp).strip() == str(server_otp).strip():
            redis_client.delete(f"otp:{email}")
            return True
        return False
    except redis.exceptions.ConnectionError as e:
        print(f"[Redis Error] Could not verify OTP: {e}")
        return False


def send_otp(user_email: str, otp: int):
    """Send the OTP to the user's email address."""
    msg = EmailMessage()
    msg["From"] = f"BlogPy Website <{blogpy_email}>"
    msg["To"] = user_email
    msg["Subject"] = "Your OTP for Password Reset"
    msg.set_content(f"""
        Hello,

        Your OTP for resetting your BlogPy account password is: {otp}

        This code is valid for 5 minutes. If you did not request a password reset, please ignore this email.

        Best regards,
        BlogPy Team
    """)

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as connection:
            connection.login(user=blogpy_email, password=app_password)
            connection.send_message(msg)
        return True, None
    except Exception as e:
        return False, str(e)



def send_contact_email(user_name: str, user_email: str, user_phone: str, user_message: str):
    """Send a contact form email. Returns (success: bool, error: str|None)."""
    # Use the same email for sending and receiving

    if not blogpy_email or not app_password:
        return False, "Email service not configured"

    msg = EmailMessage()
    msg["From"] = f"BlogPy Website <{blogpy_email}>"
    msg["To"] = blogpy_email  # Send to yourself
    msg["Reply-To"] = user_email  # So you can reply directly to the user
    msg["Subject"] = "New Contact Form Message"
    msg.set_content(f"Name: {user_name}\nEmail: {user_email}\nPhone: {user_phone}\n\nMessage:\n{user_message}")

    try:
        with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=10) as connection:
            connection.login(user=blogpy_email, password=app_password)
            connection.send_message(msg)
        return True, None
    except Exception as e:
        return False, str(e)



def seed_categories_and_tags(app, db, Category, Tag):
    default_categories = [
        "Technology",
        "Artificial Intelligence",
        "Web Development",
        "Programming",
        "Design & UI/UX",
        "Career & Growth",
        "Science",
        "Health & Wellness",
        "Business & Finance",
        "Opinion & Essays",
        "Tutorials & Guides",
        "Project Showcases",
        "Productivity",
        "Culture & Society",
        "News & Updates",
    ]

    default_tags = [
        # Tech
        "python", "javascript", "flask", "react", "ai", "ml",
        "llm", "api", "database", "cloud", "open-source", "devops",
        # Content Type
        "tutorial", "deep-dive", "opinion", "beginner", "advanced",
        "case-study", "review", "guide", "interview",
        # Career & Life
        "career", "productivity", "mental-health", "learning",
        "students", "freelancing", "remote-work",
        # General
        "trending", "finance", "startup", "research",
        "tools", "resources", "community", "writing",
    ]
    with app.app_context():
        for name in default_categories:
            exists = db.session.execute(
                db.select(Category).where(Category.name == name)
            ).scalar()
            if not exists:
                db.session.add(Category(name=name))

        for name in default_tags:
            exists = db.session.execute(
                db.select(Tag).where(Tag.name == name)
            ).scalar()
            if not exists:
                db.session.add(Tag(name=name))

        db.session.commit()


RESERVED_USERNAMES = {
    "register", "login", "logout", "forgot-password", "verify-password",
    "reset-password", "favicon.ico", "google7b0cbf552929cd5a.html",
    "all-posts", "post", "new-post", "profile", "edit-profile",
    "edit-post", "delete", "about", "contact", "like", "bookmark",
    "newsletter-subs", "sitemap.xml", "robots.txt", "too-many-requests",
    "static", "api", "admin", "user", "users", "community",
}

_USERNAME_PATTERN = re.compile(r"^[a-z0-9](?:[a-z0-9_-]{1,28}[a-z0-9])?$")


def normalize_username(raw: str) -> str:
    """Normalize a username or display name into a lowercase URL-safe slug."""
    cleaned = (raw or "").strip().lower()
    cleaned = re.sub(r"[^a-z0-9_-]+", "-", cleaned)
    cleaned = re.sub(r"[-_]{2,}", "-", cleaned)
    return cleaned.strip("-_")


def is_valid_username(username: str) -> bool:
    """Return True if username is URL-safe, 3-30 chars, and not reserved."""
    if not username or username in RESERVED_USERNAMES:
        return False
    return bool(_USERNAME_PATTERN.match(username))


def generate_unique_username(base_name: str, db, User, exclude_user_id=None) -> str:
    """Generate a unique valid username derived from base_name."""
    base = normalize_username(base_name)[:24] or "user"
    if len(base) < 3 or base in RESERVED_USERNAMES:
        base = f"user-{base}"[:24].strip("-_") or "user"

    candidate = base
    suffix = 2
    while True:
        query = db.select(User.id).where(db.func.lower(User.username) == candidate.lower())
        if exclude_user_id is not None:
            query = query.where(User.id != exclude_user_id)
        exists = db.session.execute(query).scalar_one_or_none()
        if not exists and candidate not in RESERVED_USERNAMES:
            return candidate
        candidate = f"{base[:20]}-{suffix}"
        suffix += 1


def ensure_user_username_column(app, db, User) -> None:
    """Ensure users.username exists, is backfilled for existing users, and is uniquely indexed."""
    with app.app_context():
        inspector = inspect(db.engine)
        if "users" not in inspector.get_table_names():
            return

        columns = {col["name"] for col in inspector.get_columns("users")}
        if "username" not in columns:
            db.session.execute(text("ALTER TABLE users ADD COLUMN username VARCHAR(50)"))
            db.session.commit()

        users_missing_username = db.session.execute(
            db.select(User).where((User.username.is_(None)) | (User.username == ""))
        ).scalars().all()

        if users_missing_username:
            for user in users_missing_username:
                user.username = generate_unique_username(user.name, db, User, exclude_user_id=user.id)
            db.session.commit()

        db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_users_username ON users (username)"))
        db.session.commit()


def slugify_title(title: str) -> str:
    """Convert a blog post title into a lowercase URL-safe slug."""
    cleaned = (title or "").strip().lower()
    cleaned = re.sub(r"[^a-z0-9]+", "-", cleaned)
    return cleaned.strip("-")[:220] or "post"


def generate_unique_post_slug(title: str, db, BlogPost, exclude_post_id=None) -> str:
    """Generate a unique URL slug derived from a post title."""
    base = slugify_title(title)
    candidate = base
    suffix = 2
    while True:
        query = db.select(BlogPost.id).where(BlogPost.slug == candidate)
        if exclude_post_id is not None:
            query = query.where(BlogPost.id != exclude_post_id)
        exists = db.session.execute(query).scalar_one_or_none()
        if not exists:
            return candidate
        candidate = f"{base[:200]}-{suffix}"
        suffix += 1


def ensure_post_slug_column(app, db, BlogPost) -> None:
    """Ensure blog_posts.slug exists, is backfilled for existing posts, and is uniquely indexed."""
    with app.app_context():
        inspector = inspect(db.engine)
        if "blog_posts" not in inspector.get_table_names():
            return

        columns = {col["name"] for col in inspector.get_columns("blog_posts")}
        if "slug" not in columns:
            db.session.execute(text("ALTER TABLE blog_posts ADD COLUMN slug VARCHAR(250)"))
            db.session.commit()

        posts_missing_slug = db.session.execute(
            db.select(BlogPost).where((BlogPost.slug.is_(None)) | (BlogPost.slug == ""))
        ).scalars().all()

        if posts_missing_slug:
            for post in posts_missing_slug:
                post.slug = generate_unique_post_slug(post.title, db, BlogPost, exclude_post_id=post.id)
            db.session.commit()

        db.session.execute(text("CREATE UNIQUE INDEX IF NOT EXISTS ix_blog_posts_slug ON blog_posts (slug)"))
        db.session.commit()


_FENCED_CODE_RE = re.compile(r"```([a-zA-Z0-9_+-]*)\n([\s\S]*?)```")
_INLINE_CODE_RE = re.compile(r"`([^`\n]+)`")
_MENTION_RE = re.compile(r"(^|[\s(])@([a-zA-Z0-9][a-zA-Z0-9_-]{1,48})")
_POST_PATH_RE = re.compile(r"(?<!\w)/post/([a-zA-Z0-9-]+)")


def extract_post_slugs(text_value: str | None, limit: int = 2) -> list[str]:
    """Return up to `limit` unique blog post slugs referenced via /post/<slug>."""
    if not text_value:
        return []
    seen: list[str] = []
    for slug in _POST_PATH_RE.findall(text_value):
        if slug not in seen:
            seen.append(slug)
            if len(seen) >= limit:
                break
    return seen


def format_community_text(text_value: str | None):
    """Safely render fenced code blocks, inline code, @mentions, and /post/<slug> links."""
    from markupsafe import Markup, escape

    if not text_value:
        return Markup("")

    parts: list[str] = []
    last_end = 0
    for match in _FENCED_CODE_RE.finditer(text_value):
        plain = text_value[last_end:match.start()]
        if plain:
            parts.append(_format_inline_segment(plain))
        lang = escape(match.group(1) or "")
        code = escape(match.group(2).rstrip("\n"))
        lang_attr = f' data-lang="{lang}"' if lang else ""
        parts.append(f'<pre class="community-code-block"{lang_attr}><code>{code}</code></pre>')
        last_end = match.end()

    tail = text_value[last_end:]
    if tail:
        parts.append(_format_inline_segment(tail))

    return Markup("".join(parts))


def _format_inline_segment(segment: str) -> str:
    """Escape plain text and linkify inline code, @mentions, and /post/<slug> paths."""
    from markupsafe import escape

    escaped = str(escape(segment))
    code_tokens: list[str] = []

    def _stash_code(m):
        idx = len(code_tokens)
        code_tokens.append(f'<code class="community-inline-code">{m.group(1)}</code>')
        return f"\x00CODE{idx}\x00"

    escaped = _INLINE_CODE_RE.sub(_stash_code, escaped)
    escaped = _MENTION_RE.sub(
        r'\1<a href="/\2" class="community-mention">@\2</a>',
        escaped,
    )
    escaped = _POST_PATH_RE.sub(
        r'<a href="/post/\1" class="community-post-link">/post/\1</a>',
        escaped,
    )
    for idx, html in enumerate(code_tokens):
        escaped = escaped.replace(f"\x00CODE{idx}\x00", html)
    return escaped


def create_notification(db, Notification, *, user_id: int, actor_id: int | None, kind: str, message: str, link_url: str) -> None:
    """Queue a notification for a user unless they are the actor themselves."""
    if not user_id or (actor_id is not None and user_id == actor_id):
        return
    db.session.add(
        Notification(
            user_id=user_id,
            actor_id=actor_id,
            kind=kind,
            message=message[:240],
            link_url=link_url[:300],
        )
    )


def notify_followers_of_post(db, UserFollow, Notification, *, author, post) -> None:
    """Notify all followers of `author` when a new blog post is published."""
    follower_ids = db.session.execute(
        db.select(UserFollow.follower_id).where(UserFollow.following_id == author.id)
    ).scalars().all()
    for fid in follower_ids:
        create_notification(
            db,
            Notification,
            user_id=fid,
            actor_id=author.id,
            kind="new_post",
            message=f"@{author.username} published: {post.title}",
            link_url=f"/post/{post.slug}",
        )



