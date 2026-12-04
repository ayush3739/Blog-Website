from flask import abort, render_template, redirect, url_for, flash, request, jsonify
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf
from sqlalchemy import func

from extensions import db, limiter
from forms import ProfileForm
from models import BlogPost, BookMark, Category, Comments, CommunityComment, CommunityPost, User, UserFollow
from utils import RESERVED_USERNAMES


def get_user_analytics(user_id: int) -> dict:
    """Compute creator analytics using lightweight SQL aggregates (no N+1 queries)."""
    post_totals = db.session.execute(
        db.select(
            func.count(BlogPost.id),
            func.coalesce(func.sum(BlogPost.like_count), 0),
            func.coalesce(func.sum(BlogPost.read_time), 0),
            func.coalesce(func.avg(BlogPost.read_time), 0),
        ).where(BlogPost.author_id == user_id)
    ).one()

    total_posts = int(post_totals[0] or 0)
    total_likes = int(post_totals[1] or 0)
    total_read_minutes = int(post_totals[2] or 0)
    avg_read_time = round(float(post_totals[3] or 0), 1)

    total_bookmarks_received = int(
        db.session.execute(
            db.select(func.count())
            .select_from(BookMark)
            .join(BlogPost, BookMark.post_id == BlogPost.id)
            .where(BlogPost.author_id == user_id)
        ).scalar_one()
        or 0
    )

    total_comments_received = int(
        db.session.execute(
            db.select(func.count(Comments.id))
            .join(BlogPost, Comments.post_id == BlogPost.id)
            .where(BlogPost.author_id == user_id)
        ).scalar_one()
        or 0
    )

    bm_subq = (
        db.select(BookMark.post_id, func.count().label("bm_count"))
        .group_by(BookMark.post_id)
        .subquery()
    )
    cm_subq = (
        db.select(Comments.post_id, func.count(Comments.id).label("cm_count"))
        .group_by(Comments.post_id)
        .subquery()
    )

    bm_col = func.coalesce(bm_subq.c.bm_count, 0)
    cm_col = func.coalesce(cm_subq.c.cm_count, 0)
    engagement_score = BlogPost.like_count + bm_col + cm_col

    top_rows = db.session.execute(
        db.select(
            BlogPost.id,
            BlogPost.title,
            BlogPost.slug,
            BlogPost.date,
            BlogPost.like_count,
            bm_col.label("bookmarks"),
            cm_col.label("comments"),
            Category.name.label("category_name"),
        )
        .outerjoin(bm_subq, bm_subq.c.post_id == BlogPost.id)
        .outerjoin(cm_subq, cm_subq.c.post_id == BlogPost.id)
        .outerjoin(Category, Category.id == BlogPost.category_id)
        .where(BlogPost.author_id == user_id)
        .order_by(engagement_score.desc(), BlogPost.id.desc())
        .limit(5)
    ).all()

    top_posts = [
        {
            "id": r.id,
            "title": r.title,
            "slug": r.slug,
            "date": r.date,
            "likes": int(r.like_count or 0),
            "bookmarks": int(r.bookmarks or 0),
            "comments": int(r.comments or 0),
            "total": int(r.like_count or 0) + int(r.bookmarks or 0) + int(r.comments or 0),
            "category": r.category_name or "General",
        }
        for r in top_rows
    ]
    max_engagement = max((p["total"] for p in top_posts), default=1) or 1

    cat_rows = db.session.execute(
        db.select(
            func.coalesce(Category.name, "Uncategorized").label("name"),
            func.count(BlogPost.id).label("post_count"),
            func.coalesce(func.sum(BlogPost.like_count), 0).label("likes"),
        )
        .outerjoin(Category, Category.id == BlogPost.category_id)
        .where(BlogPost.author_id == user_id)
        .group_by(Category.name)
        .order_by(func.count(BlogPost.id).desc())
        .limit(6)
    ).all()

    categories = [
        {
            "name": r.name,
            "count": int(r.post_count or 0),
            "likes": int(r.likes or 0),
            "pct": round((int(r.post_count or 0) / total_posts) * 100) if total_posts else 0,
        }
        for r in cat_rows
    ]

    return {
        "total_posts": total_posts,
        "total_likes": total_likes,
        "total_bookmarks_received": total_bookmarks_received,
        "total_comments_received": total_comments_received,
        "total_read_minutes": total_read_minutes,
        "avg_read_time": avg_read_time,
        "avg_likes_per_post": round(total_likes / total_posts, 1) if total_posts else 0,
        "avg_bookmarks_per_post": round(total_bookmarks_received / total_posts, 1) if total_posts else 0,
        "top_posts": top_posts,
        "max_engagement": max_engagement,
        "categories": categories,
    }


def _get_user_community_posts(user_id: int, page: int, per_page: int = 6):
    """Return paginated community posts authored by a user and their reply counts."""
    query = (
        db.select(CommunityPost)
        .where(CommunityPost.author_id == user_id)
        .order_by(CommunityPost.is_pinned.desc(), CommunityPost.id.desc())
    )
    pagination = db.paginate(query, page=page, per_page=per_page)
    reply_counts: dict[int, int] = {}
    if pagination.items:
        post_ids = [post.id for post in pagination.items]
        rows = db.session.execute(
            db.select(CommunityComment.post_id, func.count(CommunityComment.id))
            .where(CommunityComment.post_id.in_(post_ids))
            .group_by(CommunityComment.post_id)
        ).all()
        reply_counts = {pid: int(cnt) for pid, cnt in rows}
    return pagination, reply_counts


def _get_follow_stats(user_id: int) -> tuple[int, int]:
    """Return (follower_count, following_count) for a user."""
    followers = int(
        db.session.execute(
            db.select(func.count(UserFollow.id)).where(UserFollow.following_id == user_id)
        ).scalar_one()
        or 0
    )
    following = int(
        db.session.execute(
            db.select(func.count(UserFollow.id)).where(UserFollow.follower_id == user_id)
        ).scalar_one()
        or 0
    )
    return followers, following


def register_profile_routes(app) -> None:
    @app.route('/profile')
    @login_required
    def profile():
        analytics = get_user_analytics(current_user.id)
        active_tab = request.args.get("tab", "posts")
        if active_tab not in {"posts", "bookmarks", "comments", "analytics", "community"}:
            active_tab = "posts"
        cpage = max(1, request.args.get("cpage", 1, type=int) or 1)
        community_pagination, community_reply_counts = _get_user_community_posts(current_user.id, cpage)
        follower_count, following_count = _get_follow_stats(current_user.id)
        return render_template(
            'profile.html',
            logged_in=current_user.is_authenticated,
            user=current_user,
            analytics=analytics,
            community_pagination=community_pagination,
            community_reply_counts=community_reply_counts,
            active_tab=active_tab,
            follower_count=follower_count,
            following_count=following_count,
            csrf_token=generate_csrf(),
        )

    @app.route('/edit-profile', methods=["GET", "POST"])
    @login_required
    def edit_profile():
        user = db.get_or_404(User, current_user.id)
        form = ProfileForm(obj=user)
        if form.validate_on_submit():
            new_username = form.username.data.strip().lower()
            new_email = form.email.data.strip()

            username_taken = db.session.execute(
                db.select(User).where(
                    func.lower(User.username) == new_username,
                    User.id != user.id,
                )
            ).scalar_one_or_none()
            if username_taken:
                form.username.errors.append("That username is already taken.")
                return render_template("edit-profile.html", form=form, logged_in=current_user.is_authenticated)

            email_taken = db.session.execute(
                db.select(User).where(
                    User.email == new_email,
                    User.id != user.id,
                )
            ).scalar_one_or_none()
            if email_taken:
                form.email.errors.append("That email is already registered to another account.")
                return render_template("edit-profile.html", form=form, logged_in=current_user.is_authenticated)

            user.name = form.name.data
            user.username = new_username
            user.email = new_email
            user.bio = form.bio.data
            db.session.commit()
            flash("Profile updated successfully!", "success")
            return redirect(url_for("profile"))
        return render_template("edit-profile.html", form=form, logged_in=current_user.is_authenticated)

    @app.route('/<string:username>')
    def public_profile(username):
        normalized = username.strip().lower()
        if normalized in RESERVED_USERNAMES:
            abort(404)

        profile_user = db.session.execute(
            db.select(User).where(func.lower(User.username) == normalized)
        ).scalar_one_or_none()

        if not profile_user:
            abort(404)

        posts = db.session.execute(
            db.select(BlogPost)
            .where(BlogPost.author_id == profile_user.id)
            .order_by(BlogPost.id.desc())
        ).scalars().all()

        active_tab = request.args.get("tab", "posts")
        if active_tab not in {"posts", "community"}:
            active_tab = "posts"
        cpage = max(1, request.args.get("cpage", 1, type=int) or 1)
        community_pagination, community_reply_counts = _get_user_community_posts(profile_user.id, cpage)
        follower_count, following_count = _get_follow_stats(profile_user.id)
        is_following = False
        if current_user.is_authenticated and current_user.id != profile_user.id:
            is_following = (
                db.session.execute(
                    db.select(UserFollow.id).where(
                        UserFollow.follower_id == current_user.id,
                        UserFollow.following_id == profile_user.id,
                    )
                ).scalar_one_or_none()
                is not None
            )

        return render_template(
            'public_profile.html',
            profile_user=profile_user,
            posts=posts,
            post_count=len(posts),
            community_pagination=community_pagination,
            community_reply_counts=community_reply_counts,
            active_tab=active_tab,
            follower_count=follower_count,
            following_count=following_count,
            is_following=is_following,
            csrf_token=generate_csrf(),
            logged_in=current_user.is_authenticated,
        )

    @app.route('/follow/<string:username>', methods=["POST"])
    @limiter.limit("20 per minute")
    def toggle_follow(username):
        is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        if not current_user.is_authenticated:
            if is_ajax:
                return jsonify({"error": "auth_required", "message": "Login required to follow."}), 401
            flash("Please login to follow authors.", "error")
            return redirect(url_for("login"))

        target = db.session.execute(
            db.select(User).where(func.lower(User.username) == username.strip().lower())
        ).scalar_one_or_none()
        if not target:
            abort(404)
        if target.id == current_user.id:
            if is_ajax:
                return jsonify({"error": "cannot_follow_self"}), 400
            return redirect(url_for("public_profile", username=target.username))

        existing = db.session.execute(
            db.select(UserFollow).where(
                UserFollow.follower_id == current_user.id,
                UserFollow.following_id == target.id,
            )
        ).scalar_one_or_none()
        if existing:
            db.session.delete(existing)
            following = False
        else:
            db.session.add(UserFollow(follower_id=current_user.id, following_id=target.id))
            following = True
        db.session.commit()

        follower_count, _ = _get_follow_stats(target.id)
        if is_ajax:
            return jsonify({"following": following, "follower_count": follower_count})
        return redirect(request.referrer or url_for("public_profile", username=target.username))
