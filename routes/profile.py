from flask import abort, render_template, redirect, url_for, flash, request, jsonify
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf
from sqlalchemy import func
from sqlalchemy.orm import selectinload

from extensions import db, limiter
from forms import ProfileForm
from models import BlogPost, BookMark, Category, Comments, CommunityComment, CommunityPost, Notification, User, UserFollow
from utils import RESERVED_USERNAMES, create_notification


def get_user_analytics(user_id: int) -> dict:
    """Compute creator analytics using lightweight SQL aggregates (no N+1 queries)."""
    post_totals = db.session.execute(
        db.select(
            func.count(BlogPost.id),
            func.coalesce(func.sum(BlogPost.like_count), 0),
            func.coalesce(func.sum(BlogPost.read_time), 0),
            func.coalesce(func.avg(BlogPost.read_time), 0),
            func.coalesce(func.sum(BlogPost.view_count), 0),
        ).where(BlogPost.author_id == user_id)
    ).one()

    total_posts = int(post_totals[0] or 0)
    total_likes = int(post_totals[1] or 0)
    total_read_minutes = int(post_totals[2] or 0)
    avg_read_time = round(float(post_totals[3] or 0), 1)
    total_views = int(post_totals[4] or 0)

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
            BlogPost.view_count,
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
            "views": int(r.view_count or 0),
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
        "total_views": total_views,
        "total_likes": total_likes,
        "total_bookmarks_received": total_bookmarks_received,
        "total_comments_received": total_comments_received,
        "total_read_minutes": total_read_minutes,
        "avg_read_time": avg_read_time,
        "avg_views_per_post": round(total_views / total_posts, 1) if total_posts else 0,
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


def _get_follow_lists(user_id: int) -> tuple[list[User], list[User]]:
    """Return (followers_list, following_list) for a user."""
    followers_list = db.session.execute(
        db.select(User)
        .join(UserFollow, UserFollow.follower_id == User.id)
        .where(UserFollow.following_id == user_id)
        .order_by(UserFollow.id.desc())
    ).scalars().all()
    following_list = db.session.execute(
        db.select(User)
        .join(UserFollow, UserFollow.following_id == User.id)
        .where(UserFollow.follower_id == user_id)
        .order_by(UserFollow.id.desc())
    ).scalars().all()
    return followers_list, following_list


def register_profile_routes(app) -> None:
    @app.route('/profile')
    @login_required
    def profile():
        active_tab = request.args.get("tab", "posts")
        if active_tab not in {"posts", "bookmarks", "comments", "community", "following", "network", "analytics"}:
            active_tab = "posts"
        cpage = max(1, request.args.get("cpage", 1, type=int) or 1)

        posts_count = int(
            db.session.execute(
                db.select(func.count(BlogPost.id)).where(BlogPost.author_id == current_user.id)
            ).scalar_one() or 0
        )
        comments_count = int(
            db.session.execute(
                db.select(func.count(Comments.id)).where(Comments.author_id == current_user.id)
            ).scalar_one() or 0
        )
        community_count = int(
            db.session.execute(
                db.select(func.count(CommunityPost.id)).where(CommunityPost.author_id == current_user.id)
            ).scalar_one() or 0
        )
        follower_count, following_count = _get_follow_stats(current_user.id)

        user_posts = db.session.execute(
            db.select(BlogPost)
            .options(selectinload(BlogPost.category))
            .where(BlogPost.author_id == current_user.id)
            .order_by(BlogPost.id.desc())
        ).scalars().all()

        analytics = get_user_analytics(current_user.id) if active_tab == "analytics" else None
        community_pagination = None
        community_reply_counts = {}
        if active_tab == "community":
            community_pagination, community_reply_counts = _get_user_community_posts(current_user.id, cpage)

        followers_users, following_users = ([], [])
        my_following_ids: set[int] = set()
        following_posts = []
        if active_tab in {"network", "following"}:
            followers_users, following_users = _get_follow_lists(current_user.id)
            my_following_ids = {u.id for u in following_users}
            if active_tab == "following" and my_following_ids:
                following_posts = db.session.execute(
                    db.select(BlogPost)
                    .options(selectinload(BlogPost.author), selectinload(BlogPost.category))
                    .where(BlogPost.author_id.in_(my_following_ids))
                    .order_by(BlogPost.id.desc())
                    .limit(20)
                ).scalars().all()

        return render_template(
            'profile.html',
            logged_in=current_user.is_authenticated,
            user=current_user,
            user_posts=user_posts,
            posts_count=posts_count,
            comments_count=comments_count,
            community_count=community_count,
            analytics=analytics,
            community_pagination=community_pagination,
            community_reply_counts=community_reply_counts,
            active_tab=active_tab,
            follower_count=follower_count,
            following_count=following_count,
            followers_users=followers_users,
            following_users=following_users,
            following_posts=following_posts,
            my_following_ids=my_following_ids,
            csrf_token=generate_csrf(),
        )

    @app.route('/api/profile/tab/<string:tab_name>')
    @login_required
    def api_profile_tab(tab_name):
        if tab_name == "bookmarks":
            rows = db.session.execute(
                db.select(BlogPost)
                .join(BookMark, BookMark.post_id == BlogPost.id)
                .where(BookMark.user_id == current_user.id)
                .order_by(BlogPost.id.desc())
            ).scalars().all()
            return jsonify({
                "items": [
                    {"title": p.title, "subtitle": p.subtitle, "slug": p.slug, "date": p.date}
                    for p in rows
                ]
            })

        if tab_name == "comments":
            rows = db.session.execute(
                db.select(Comments)
                .options(selectinload(Comments.parent_post))
                .where(Comments.author_id == current_user.id)
                .order_by(Comments.created_at.desc())
                .limit(30)
            ).scalars().all()
            return jsonify({
                "items": [
                    {
                        "post_title": c.parent_post.title if c.parent_post else "",
                        "post_slug": c.parent_post.slug if c.parent_post else "",
                        "text": c.text,
                        "date": c.created_at.strftime("%b %d, %Y"),
                    }
                    for c in rows
                ]
            })

        if tab_name == "community":
            cpage = max(1, request.args.get("cpage", 1, type=int) or 1)
            pagination, reply_counts = _get_user_community_posts(current_user.id, cpage)
            return jsonify({
                "page": pagination.page,
                "pages": pagination.pages,
                "has_prev": pagination.has_prev,
                "has_next": pagination.has_next,
                "prev_num": pagination.prev_num,
                "next_num": pagination.next_num,
                "items": [
                    {
                        "id": cp.id,
                        "title": cp.title,
                        "body": cp.body,
                        "flair": cp.flair,
                        "is_pinned": cp.is_pinned,
                        "is_locked": cp.is_locked,
                        "solved": bool(cp.solved_comment_id),
                        "like_count": cp.like_count,
                        "reply_count": reply_counts.get(cp.id, 0),
                        "date": cp.created_at.strftime("%b %d, %Y"),
                    }
                    for cp in pagination.items
                ],
            })

        if tab_name == "following":
            following_ids = db.session.execute(
                db.select(UserFollow.following_id).where(UserFollow.follower_id == current_user.id)
            ).scalars().all()
            if not following_ids:
                return jsonify({"items": []})
            rows = db.session.execute(
                db.select(BlogPost)
                .options(selectinload(BlogPost.author), selectinload(BlogPost.category))
                .where(BlogPost.author_id.in_(following_ids))
                .order_by(BlogPost.id.desc())
                .limit(20)
            ).scalars().all()
            return jsonify({
                "items": [
                    {
                        "title": p.title,
                        "subtitle": p.subtitle,
                        "slug": p.slug,
                        "date": p.date,
                        "author_username": p.author.username,
                        "category": p.category.name if p.category else "",
                    }
                    for p in rows
                ]
            })

        if tab_name == "network":
            followers_users, following_users = _get_follow_lists(current_user.id)
            following_set = {u.id for u in following_users}
            return jsonify({
                "followers": [
                    {
                        "id": u.id,
                        "username": u.username,
                        "name": u.name,
                        "is_following": u.id in following_set,
                    }
                    for u in followers_users
                ],
                "following": [
                    {"id": u.id, "username": u.username, "name": u.name, "is_following": True}
                    for u in following_users
                ],
            })

        if tab_name == "analytics":
            return jsonify(get_user_analytics(current_user.id))

        abort(404)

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
        if active_tab not in {"posts", "community", "network"}:
            active_tab = "posts"
        cpage = max(1, request.args.get("cpage", 1, type=int) or 1)
        community_pagination, community_reply_counts = _get_user_community_posts(profile_user.id, cpage)
        follower_count, following_count = _get_follow_stats(profile_user.id)
        followers_users, following_users = _get_follow_lists(profile_user.id)
        my_following_ids: set[int] = set()
        if current_user.is_authenticated:
            my_following_ids = set(
                db.session.execute(
                    db.select(UserFollow.following_id).where(UserFollow.follower_id == current_user.id)
                ).scalars().all()
            )
        is_following = profile_user.id in my_following_ids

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
            followers_users=followers_users,
            following_users=following_users,
            my_following_ids=my_following_ids,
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
            create_notification(
                db,
                Notification,
                user_id=target.id,
                actor_id=current_user.id,
                kind="follow",
                message=f"@{current_user.username} started following you",
                link_url=f"/{current_user.username}",
            )
        db.session.commit()

        follower_count, _ = _get_follow_stats(target.id)
        if is_ajax:
            return jsonify({"following": following, "follower_count": follower_count})
        return redirect(request.referrer or url_for("public_profile", username=target.username))

    @app.route('/api/notifications')
    @login_required
    def api_notifications():
        items = db.session.execute(
            db.select(Notification)
            .where(
                Notification.user_id == current_user.id,
                Notification.is_read.is_(False),
            )
            .order_by(Notification.id.desc())
            .limit(10)
        ).scalars().all()
        return jsonify({
            "unread_count": len(items),
            "items": [
                {
                    "id": n.id,
                    "kind": n.kind,
                    "message": n.message,
                    "link_url": n.link_url,
                    "is_read": n.is_read,
                    "created_at": n.created_at.strftime("%b %d"),
                }
                for n in items
            ],
        })

    @app.route('/notifications/<int:notif_id>/read')
    @login_required
    def read_notification(notif_id):
        notif = db.get_or_404(Notification, notif_id)
        if notif.user_id != current_user.id:
            abort(403)
        if not notif.is_read:
            notif.is_read = True
            db.session.commit()
        return redirect(notif.link_url or url_for("get_all_posts"))

    @app.route('/notifications/read-all', methods=["POST"])
    @login_required
    def read_all_notifications():
        db.session.execute(
            db.update(Notification)
            .where(Notification.user_id == current_user.id, Notification.is_read.is_(False))
            .values(is_read=True)
        )
        db.session.commit()
        if request.headers.get("X-Requested-With") == "XMLHttpRequest":
            return jsonify({"ok": True})
        return redirect(request.referrer or url_for("get_all_posts"))
