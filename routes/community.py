import bleach
from flask import abort, flash, jsonify, redirect, render_template, request, url_for
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf
from sqlalchemy import func, or_
from sqlalchemy.orm import selectinload

from extensions import admin_only, db, limiter
from forms import COMMUNITY_FLAIRS, CommunityCommentForm, CommunityPostForm
from models import CommunityComment, CommunityLike, CommunityPost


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
            .options(selectinload(CommunityPost.author))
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

        posts_with_counts = [(post, reply_counts.get(post.id, 0)) for post in pagination.items]

        return render_template(
            "community/index.html",
            posts_pagination=pagination,
            posts=posts_with_counts,
            flair=flair,
            flairs=[f[0] for f in COMMUNITY_FLAIRS],
            q=q,
            sort=sort_by,
            liked_post_ids=liked_post_ids,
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
            .options(selectinload(CommunityPost.author))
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

        return render_template(
            "community/thread.html",
            post=post,
            comments=comments,
            total_replies=int(total_replies or 0),
            user_liked=user_liked,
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
        db.session.commit()
        return redirect(url_for("community_thread", post_id=post.id))
