import bleach
from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf
from sqlalchemy import func, or_
from sqlalchemy.orm import selectinload

from extensions import admin_only, db, limiter
from forms import COMMUNITY_FLAIRS, CommunityCommentForm, CommunityPostForm
from models import BlogPost, CommunityComment, CommunityLike, CommunityPollOption, CommunityPollVote, CommunityPost, Notification, User, UserFollow
from utils import create_notification, extract_post_slugs


def _load_embedded_posts(community_posts) -> dict[int, list[BlogPost]]:
    """Batch-load BlogPost objects referenced via /post/<slug> in community post bodies."""
    post_slug_map: dict[int, list[str]] = {}
    all_slugs: set[str] = set()
    for cpost in community_posts:
        slugs = extract_post_slugs(cpost.body, limit=2)
        if slugs:
            post_slug_map[cpost.id] = slugs
            all_slugs.update(slugs)
    if not all_slugs:
        return {}
    blog_posts = db.session.execute(
        db.select(BlogPost)
        .options(selectinload(BlogPost.author), selectinload(BlogPost.category))
        .where(BlogPost.slug.in_(all_slugs))
    ).scalars().all()
    by_slug = {bp.slug: bp for bp in blog_posts}
    return {
        pid: [by_slug[s] for s in slugs if s in by_slug]
        for pid, slugs in post_slug_map.items()
    }


def register_community_routes(app) -> None:
    @app.route("/community")
    def community_feed():
        page = request.args.get("page", 1, type=int)
        flair = request.args.get("flair", "", type=str).strip()
        q = request.args.get("q", "", type=str).strip()
        sort_by = request.args.get("sort", "newest", type=str).strip()

        reply_subq = (
            db.select(
                CommunityComment.post_id,
                func.count(CommunityComment.id).label("reply_count"),
            )
            .group_by(CommunityComment.post_id)
            .subquery()
        )
        reply_col = func.coalesce(reply_subq.c.reply_count, 0)

        query = (
            db.select(CommunityPost)
            .options(
                selectinload(CommunityPost.author),
                selectinload(CommunityPost.poll_options),
            )
            .outerjoin(reply_subq, reply_subq.c.post_id == CommunityPost.id)
        )

        valid_flairs = {f[0] for f in COMMUNITY_FLAIRS}
        if flair in valid_flairs:
            query = query.where(CommunityPost.flair == flair)
        else:
            flair = ""

        if q:
            term = f"%{q}%"
            query = query.where(
                or_(
                    CommunityPost.title.ilike(term),
                    CommunityPost.body.ilike(term),
                )
            )

        if sort_by == "likes":
            query = query.order_by(
                CommunityPost.is_pinned.desc(),
                CommunityPost.like_count.desc(),
                CommunityPost.id.desc(),
            )
        elif sort_by == "discussed":
            query = query.order_by(
                CommunityPost.is_pinned.desc(),
                reply_col.desc(),
                CommunityPost.id.desc(),
            )
        else:
            sort_by = "newest"
            query = query.order_by(
                CommunityPost.is_pinned.desc(),
                CommunityPost.id.desc(),
            )

        pagination = db.paginate(query, page=page, per_page=12)

        reply_counts: dict[int, int] = {}
        liked_post_ids: set[int] = set()
        user_votes: dict[int, int] = {}
        if pagination.items:
            post_ids = [post.id for post in pagination.items]
            count_rows = db.session.execute(
                db.select(CommunityComment.post_id, func.count(CommunityComment.id))
                .where(CommunityComment.post_id.in_(post_ids))
                .group_by(CommunityComment.post_id)
            ).all()
            reply_counts = {pid: int(cnt) for pid, cnt in count_rows}

            if current_user.is_authenticated:
                liked_post_ids = set(
                    db.session.execute(
                        db.select(CommunityLike.post_id).where(
                            CommunityLike.user_id == current_user.id,
                            CommunityLike.post_id.in_(post_ids),
                        )
                    ).scalars().all()
                )
                vote_rows = db.session.execute(
                    db.select(CommunityPollVote.post_id, CommunityPollVote.option_id).where(
                        CommunityPollVote.user_id == current_user.id,
                        CommunityPollVote.post_id.in_(post_ids),
                    )
                ).all()
                user_votes = {pid: oid for pid, oid in vote_rows}

        posts_with_counts = [(post, reply_counts.get(post.id, 0)) for post in pagination.items]
        embedded_posts = _load_embedded_posts(pagination.items)

        trending_posts = db.session.execute(
            db.select(CommunityPost)
            .options(selectinload(CommunityPost.author))
            .order_by(CommunityPost.like_count.desc(), CommunityPost.id.desc())
            .limit(4)
        ).scalars().all()

        suggested_query = db.select(User).order_by(User.id.asc()).limit(4)
        if current_user.is_authenticated:
            suggested_query = db.select(User).where(User.id != current_user.id).order_by(User.id.asc()).limit(4)
        suggested_users = db.session.execute(suggested_query).scalars().all()

        following_ids: set[int] = set()
        if current_user.is_authenticated and suggested_users:
            following_ids = set(
                db.session.execute(
                    db.select(UserFollow.following_id).where(
                        UserFollow.follower_id == current_user.id,
                        UserFollow.following_id.in_([u.id for u in suggested_users]),
                    )
                ).scalars().all()
            )

        return render_template(
            "community/index.html",
            posts_pagination=pagination,
            posts=posts_with_counts,
            embedded_posts=embedded_posts,
            trending_posts=trending_posts,
            suggested_users=suggested_users,
            following_ids=following_ids,
            flair=flair,
            flairs=[f[0] for f in COMMUNITY_FLAIRS],
            q=q,
            sort=sort_by,
            liked_post_ids=liked_post_ids,
            user_votes=user_votes,
            form=CommunityPostForm(),
            csrf_token=generate_csrf(),
            logged_in=current_user.is_authenticated,
        )

    @app.route("/community/new", methods=["POST"])
    @login_required
    @limiter.limit("5 per hour")
    def community_new_post():
        form = CommunityPostForm()
        if form.validate_on_submit():
            clean_title = bleach.clean(form.title.data.strip(), tags=[], strip=True)
            clean_body = bleach.clean(form.body.data.strip(), tags=[], strip=True)
            new_post = CommunityPost(
                title=clean_title,
                body=clean_body,
                flair=form.flair.data,
                author=current_user,
            )
            db.session.add(new_post)
            db.session.flush()

            raw_options = [
                bleach.clean(opt.strip(), tags=[], strip=True)[:160]
                for opt in request.form.getlist("poll_options")
            ]
            clean_options = [opt for opt in raw_options if opt][:4]
            if len(clean_options) >= 2:
                for opt_text in clean_options:
                    db.session.add(CommunityPollOption(post=new_post, text=opt_text))

            db.session.commit()
            flash("Posted to Community!", "success")
            return redirect(url_for("community_thread", post_id=new_post.id))

        for field_errors in form.errors.values():
            for err in field_errors:
                flash(err, "error")
        return redirect(url_for("community_feed"))

    @app.route("/community/<int:post_id>", methods=["GET", "POST"])
    @limiter.limit("10 per minute", methods=["POST"])
    def community_thread(post_id):
        post = db.session.execute(
            db.select(CommunityPost)
            .options(
                selectinload(CommunityPost.author),
                selectinload(CommunityPost.poll_options),
            )
            .where(CommunityPost.id == post_id)
        ).scalar_one_or_none()
        if not post:
            abort(404)

        form = CommunityCommentForm()
        if form.validate_on_submit():
            if not current_user.is_authenticated:
                flash("You need to login to reply.", "error")
                return redirect(url_for("login"))

            if post.is_locked and not getattr(current_user, "is_admin", False):
                flash("This discussion is locked.", "error")
                return redirect(url_for("community_thread", post_id=post.id))

            parent_comment = None
            parent_id_raw = form.parent_id.data
            if parent_id_raw:
                parent_comment = db.session.get(CommunityComment, int(parent_id_raw))
                if not parent_comment or parent_comment.post_id != post.id:
                    abort(400)

            clean_text = bleach.clean(form.comment.data.strip(), tags=[], strip=True)
            reply = CommunityComment(
                post=post,
                author=current_user,
                parent=parent_comment,
                text=clean_text,
            )
            db.session.add(reply)
            db.session.flush()
            if parent_comment:
                create_notification(
                    db,
                    Notification,
                    user_id=parent_comment.author_id,
                    actor_id=current_user.id,
                    kind="reply",
                    message=f"@{current_user.username} replied to your comment on: {post.title}",
                    link_url=f"/community/{post.id}",
                )
            else:
                create_notification(
                    db,
                    Notification,
                    user_id=post.author_id,
                    actor_id=current_user.id,
                    kind="reply",
                    message=f"@{current_user.username} replied to: {post.title}",
                    link_url=f"/community/{post.id}",
                )
            db.session.commit()
            return redirect(url_for("community_thread", post_id=post.id))

        comments = (
            db.session.execute(
                db.select(CommunityComment)
                .options(
                    selectinload(CommunityComment.author),
                    selectinload(CommunityComment.replies).selectinload(CommunityComment.author),
                )
                .where(
                    CommunityComment.post_id == post.id,
                    CommunityComment.parent_id.is_(None),
                )
                .order_by(CommunityComment.id.asc())
            )
            .scalars()
            .all()
        )

        total_replies = db.session.execute(
            db.select(func.count(CommunityComment.id)).where(CommunityComment.post_id == post.id)
        ).scalar_one()

        user_liked = False
        user_vote_option_id = None
        if current_user.is_authenticated:
            user_liked = (
                db.session.execute(
                    db.select(CommunityLike.post_id).where(
                        CommunityLike.user_id == current_user.id,
                        CommunityLike.post_id == post.id,
                    )
                ).scalar_one_or_none()
                is not None
            )
            user_vote_option_id = db.session.execute(
                db.select(CommunityPollVote.option_id).where(
                    CommunityPollVote.user_id == current_user.id,
                    CommunityPollVote.post_id == post.id,
                )
            ).scalar_one_or_none()

        embedded_posts = _load_embedded_posts([post]).get(post.id, [])

        return render_template(
            "community/thread.html",
            post=post,
            embedded_posts=embedded_posts,
            comments=comments,
            total_replies=int(total_replies or 0),
            user_liked=user_liked,
            user_vote_option_id=user_vote_option_id,
            form=form,
            csrf_token=generate_csrf(),
            logged_in=current_user.is_authenticated,
        )

    @app.route("/community/<int:post_id>/like", methods=["POST"])
    @limiter.limit("15 per minute")
    def community_like_toggle(post_id):
        is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        if not current_user.is_authenticated:
            if is_ajax:
                return jsonify({"error": "auth_required", "message": "Login required to upvote."}), 401
            flash("You need to login to upvote.", "error")
            return redirect(url_for("login"))

        post = db.session.get(CommunityPost, post_id)
        if not post:
            abort(404)

        existing = db.session.execute(
            db.select(CommunityLike).where(
                CommunityLike.user_id == current_user.id,
                CommunityLike.post_id == post_id,
            )
        ).scalar_one_or_none()

        if existing:
            db.session.delete(existing)
            liked = False
        else:
            db.session.add(CommunityLike(user_id=current_user.id, post_id=post_id))
            liked = True

        db.session.flush()
        actual_count = db.session.execute(
            db.select(func.count()).select_from(CommunityLike).where(CommunityLike.post_id == post_id)
        ).scalar_one()
        post.like_count = max(0, int(actual_count))
        db.session.commit()

        if is_ajax:
            return jsonify({"like_count": post.like_count, "liked": liked})
        return redirect(request.referrer or url_for("community_thread", post_id=post_id))

    @app.route("/community/<int:post_id>/delete", methods=["POST"])
    @login_required
    def community_delete_post(post_id):
        post = db.get_or_404(CommunityPost, post_id)
        if not (current_user.is_admin or post.author_id == current_user.id):
            abort(403)
        db.session.delete(post)
        db.session.commit()
        flash("Discussion deleted.", "success")
        return redirect(url_for("community_feed"))

    @app.route("/community/<int:post_id>/pin", methods=["POST"])
    @admin_only
    def community_toggle_pin(post_id):
        post = db.get_or_404(CommunityPost, post_id)
        post.is_pinned = not post.is_pinned
        db.session.commit()
        flash("Discussion pinned." if post.is_pinned else "Discussion unpinned.", "success")
        return redirect(url_for("community_thread", post_id=post.id))

    @app.route("/community/<int:post_id>/lock", methods=["POST"])
    @admin_only
    def community_toggle_lock(post_id):
        post = db.get_or_404(CommunityPost, post_id)
        post.is_locked = not post.is_locked
        db.session.commit()
        flash("Discussion locked." if post.is_locked else "Discussion unlocked.", "success")
        return redirect(url_for("community_thread", post_id=post.id))

    @app.route("/community/<int:post_id>/solve/<int:comment_id>", methods=["POST"])
    @login_required
    def community_toggle_solve(post_id, comment_id):
        post = db.get_or_404(CommunityPost, post_id)
        if not (current_user.is_admin or post.author_id == current_user.id):
            abort(403)
        comment = db.get_or_404(CommunityComment, comment_id)
        if comment.post_id != post.id:
            abort(400)
        post.solved_comment_id = None if post.solved_comment_id == comment.id else comment.id
        if post.solved_comment_id == comment.id:
            create_notification(
                db,
                Notification,
                user_id=comment.author_id,
                actor_id=current_user.id,
                kind="accepted_answer",
                message=f"Your reply was marked as the Accepted Answer on: {post.title}",
                link_url=f"/community/{post.id}",
            )
        db.session.commit()
        return redirect(url_for("community_thread", post_id=post.id))

    @app.route("/community/<int:post_id>/vote/<int:option_id>", methods=["POST"])
    @limiter.limit("20 per minute")
    def community_poll_vote(post_id, option_id):
        is_ajax = request.headers.get("X-Requested-With") == "XMLHttpRequest"
        if not current_user.is_authenticated:
            if is_ajax:
                return jsonify({"error": "auth_required", "message": "Login required to vote."}), 401
            flash("You need to login to vote.", "error")
            return redirect(url_for("login"))

        post = db.session.execute(
            db.select(CommunityPost)
            .options(selectinload(CommunityPost.poll_options))
            .where(CommunityPost.id == post_id)
        ).scalar_one_or_none()
        if not post:
            abort(404)

        option = db.session.get(CommunityPollOption, option_id)
        if not option or option.post_id != post.id:
            abort(404)

        existing_vote = db.session.execute(
            db.select(CommunityPollVote).where(
                CommunityPollVote.user_id == current_user.id,
                CommunityPollVote.post_id == post.id,
            )
        ).scalar_one_or_none()

        if existing_vote:
            existing_vote.option_id = option.id
        else:
            db.session.add(CommunityPollVote(user_id=current_user.id, post_id=post.id, option_id=option.id))

        db.session.flush()
        for opt in post.poll_options:
            cnt = db.session.execute(
                db.select(func.count())
                .select_from(CommunityPollVote)
                .where(CommunityPollVote.option_id == opt.id)
            ).scalar_one()
            opt.vote_count = int(cnt or 0)
        db.session.commit()

        total_votes = sum(o.vote_count for o in post.poll_options)
        if is_ajax:
            return jsonify({
                "selected_option_id": option.id,
                "total_votes": total_votes,
                "options": [
                    {
                        "id": o.id,
                        "vote_count": o.vote_count,
                        "pct": round((o.vote_count / total_votes) * 100) if total_votes else 0,
                    }
                    for o in post.poll_options
                ],
            })
        return redirect(request.referrer or url_for("community_thread", post_id=post.id))
