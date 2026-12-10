from datetime import date
import math
import time

import bleach
from flask import abort, render_template, redirect, url_for, flash, request, jsonify, session
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf
from sqlalchemy import or_
from sqlalchemy.orm import selectinload

from extensions import db, limiter
from forms import CreatePostForm, CommentForm, newsletterForm
from models import BlogPost, Like, BookMark, Category, Tag, Comments, Series, UserFollow, Notification
from utils import generate_unique_post_slug, notify_followers_of_post, redis_client

# Global storage for caching trending posts and category IDs
trending_cache = {"posts": [], "last_updated": 0}
category_id_cache = {}
TRENDING_CACHE_TTL = 900  # 15 min


def _resolve_post_series(form: CreatePostForm, author_id: int) -> tuple[int | None, int | None]:
    """Return (series_id, series_order) from form selection or newly created series."""
    new_title = (form.new_series_title.data or "").strip()
    order = form.series_order.data
    if new_title:
        series = Series(
            title=new_title,
            slug=generate_unique_post_slug(new_title, db, Series),
            author_id=author_id,
        )
        db.session.add(series)
        db.session.flush()
        return series.id, order or 1
    sid = form.series_id.data or 0
    if sid > 0:
        series = db.session.get(Series, sid)
        if series and (series.author_id == author_id or current_user.is_admin):
            return series.id, order
    return None, None


def register_post_routes(app) -> None:
    @app.route('/')
    def get_all_posts():
        result = db.paginate(db.select(BlogPost).order_by(BlogPost.id.desc()), per_page=10)

        current_time = time.time()

        # Update the cache if it's empty or 15 minutes have passed
        if not trending_cache["posts"] or (current_time - trending_cache["last_updated"] > TRENDING_CACHE_TTL):
            top_posts = db.session.execute(
                db.select(BlogPost).order_by(BlogPost.like_count.desc().nullslast(), BlogPost.id.desc()).limit(3)
            ).scalars().all()

            # Store as dictionaries to prevent SQLAlchemy "DetachedInstanceError" when the DB session closes
            trending_cache["posts"] = [
                {
                    "id": p.id,
                    "slug": p.slug,
                    "title": p.title,
                    "subtitle": p.subtitle,
                    "date": p.date,
                    "read_time": p.read_time,
                    "category": {"name": p.category.name} if p.category else None,
                }
                for p in top_posts
            ]
            trending_cache["last_updated"] = current_time

        trending_posts = trending_cache["posts"]

        # Use cached category IDs or fetch them once if the cache is empty
        if not category_id_cache:
            categories = db.session.execute(
                db.select(Category).where(Category.name.in_(['Web Development', 'Design & UI/UX', 'Opinion & Essays']))
            ).scalars().all()
            category_id_cache.update({c.name: c.id for c in categories})

        dev_category_id = category_id_cache.get('Web Development')
        design_category_id = category_id_cache.get('Design & UI/UX')
        opinion_category_id = category_id_cache.get('Opinion & Essays')
        newsletter_form = newsletterForm()

        # AJAX request — return only the posts partial, not the full page
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return render_template(
                "_posts.html",
                all_posts=result,
                trending_posts=trending_posts,
                logged_in=current_user.is_authenticated,
                dev_category_id=dev_category_id,
                design_category_id=design_category_id,
                opinion_category_id=opinion_category_id,
                newsletter_form=newsletter_form,
            )
        return render_template(
            "index.html",
            all_posts=result,
            trending_posts=trending_posts,
            logged_in=current_user.is_authenticated,
            dev_category_id=dev_category_id,
            design_category_id=design_category_id,
            opinion_category_id=opinion_category_id,
            newsletter_form=newsletter_form,
        )

    @app.route('/all-posts')
    @limiter.limit("15 per minute", methods=["GET", "POST"])
    def all_posts():
        page = request.args.get('page', 1, type=int)
        q = request.args.get('q', '', type=str)
        sort_by = request.args.get('sort', 'newest', type=str)
        category_id = request.args.get('category', type=int)
        tag_id = request.args.get('tag', type=int)
        feed = request.args.get('feed', 'all', type=str).strip()

        query = db.select(BlogPost)

        if feed == 'following' and current_user.is_authenticated:
            following_ids = db.session.execute(
                db.select(UserFollow.following_id).where(UserFollow.follower_id == current_user.id)
            ).scalars().all()
            if following_ids:
                query = query.where(BlogPost.author_id.in_(following_ids))
            else:
                query = query.where(BlogPost.id == -1)
        else:
            feed = 'all'

        if q:
            search_term = f"%{q}%"
            query = query.where(or_(
                BlogPost.title.ilike(search_term),
                BlogPost.subtitle.ilike(search_term),
            ))

        if sort_by == 'oldest':
            query = query.order_by(BlogPost.id.asc())
        elif sort_by == 'likes':
            query = query.order_by(BlogPost.like_count.desc().nullslast(), BlogPost.id.desc())
        else:
            query = query.order_by(BlogPost.id.desc())

        if category_id:
            query = query.where(BlogPost.category_id == category_id)
        if tag_id:
            query = query.join(BlogPost.tags).where(Tag.id == tag_id)

        posts = db.paginate(query, page=page, per_page=10)

        return render_template(
            "all-posts.html",
            posts=posts,
            q=q,
            sort=sort_by,
            feed=feed,
            logged_in=current_user.is_authenticated,
            Category=Category,
            Tag=Tag,
        )

    @app.route("/post/<int:post_id>")
    def show_post_by_id(post_id):
        post = db.get_or_404(BlogPost, post_id)
        return redirect(url_for("show_post", slug=post.slug), code=301)

    @app.route("/post/<string:slug>", methods=["GET", "POST"])
    @limiter.limit("10 per minute", methods=["POST"])
    def show_post(slug):
        requested_post = db.session.execute(
            db.select(BlogPost).where(BlogPost.slug == slug)
        ).scalar_one_or_none()

        if not requested_post:
            abort(404)

        post_id = requested_post.id

        if current_user.is_authenticated:
            existing_like = db.session.execute(
                db.select(Like).where(
                    Like.user_id == current_user.id,
                    Like.post_id == post_id,
                )
            ).scalar_one_or_none()

            existing_bookmark = db.session.execute(
                db.select(BookMark).where(
                    BookMark.user_id == current_user.id,
                    BookMark.post_id == post_id,
                )
            ).scalar_one_or_none()

            user_liked = existing_like is not None
            user_marked = existing_bookmark is not None
            is_following_author = (
                current_user.id != requested_post.author_id
                and db.session.execute(
                    db.select(UserFollow.id).where(
                        UserFollow.follower_id == current_user.id,
                        UserFollow.following_id == requested_post.author_id,
                    )
                ).scalar_one_or_none()
                is not None
            )
        else:
            user_liked = False
            user_marked = False
            is_following_author = False

        page = request.args.get('page', 1, type=int)
        comments_pagination = db.paginate(
            db.select(Comments)
            .options(
                selectinload(Comments.comment_author),
                selectinload(Comments.replies).selectinload(Comments.comment_author),
            )
            .where(Comments.post_id == post_id, Comments.parent_id == None),
            page=page,
            per_page=3,
        )
        comments = comments_pagination.items

        comment_form = CommentForm()

        if comment_form.validate_on_submit():
            if not current_user.is_authenticated:
                flash("You need to login or register to comment.")
                return redirect(url_for('login'))
            parent_comment = None
            parent_id = comment_form.parent_id.data

            if parent_id:
                parent_id = int(parent_id)
                parent_comment = db.session.get(Comments, parent_id)
                if parent_comment and parent_comment.post_id != post_id:
                    abort(400)
            clean_text = bleach.clean(
                comment_form.comment.data,
                tags=[],
                strip=True,
            )
            new_comment = Comments(
                text=clean_text,
                comment_author=current_user,
                parent_post=requested_post,
                parent=parent_comment,
            )
            db.session.add(new_comment)
            db.session.commit()
            return redirect(url_for('show_post', slug=requested_post.slug))

        # AJAX: Only return the next batch of comments (for load more)
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return render_template(
                "_comments.html",
                comments=comments,
                post=requested_post,
                form=comment_form,
                logged_in=current_user.is_authenticated,
                comments_pagination=comments_pagination,
            )

        series_posts = []
        prev_part = None
        next_part = None
        current_part_index = None
        if requested_post.series_id:
            series_posts = db.session.execute(
                db.select(BlogPost)
                .where(BlogPost.series_id == requested_post.series_id)
                .order_by(BlogPost.series_order.asc(), BlogPost.id.asc())
            ).scalars().all()
            for idx, sp in enumerate(series_posts):
                if sp.id == requested_post.id:
                    current_part_index = idx + 1
                    if idx > 0:
                        prev_part = series_posts[idx - 1]
                    if idx + 1 < len(series_posts):
                        next_part = series_posts[idx + 1]
                    break

        related_posts = []
        if requested_post.category_id:
            related_posts = db.session.execute(
                db.select(BlogPost)
                .where(
                    BlogPost.category_id == requested_post.category_id,
                    BlogPost.id != requested_post.id,
                )
                .order_by(BlogPost.like_count.desc(), BlogPost.id.desc())
                .limit(3)
            ).scalars().all()

        return render_template(
            "post.html",
            post=requested_post,
            form=comment_form,
            comments=comments,
            comments_pagination=comments_pagination,
            logged_in=current_user.is_authenticated,
            user_liked=user_liked,
            user_marked=user_marked,
            is_following_author=is_following_author,
            csrf_token=generate_csrf(),
            series_posts=series_posts,
            prev_part=prev_part,
            next_part=next_part,
            current_part_index=current_part_index,
            related_posts=related_posts,
        )

    @app.route("/new-post", methods=["GET", "POST"])
    @limiter.limit("5 per minute")
    @login_required
    def add_new_post():
        form = CreatePostForm()
        form.category.choices = [(0, "— Select a category —")] + [
            (c.id, c.name) for c in db.session.execute(db.select(Category)).scalars().all()
        ]
        form.tags.choices = [(t.id, t.name) for t in db.session.execute(db.select(Tag)).scalars().all()]
        user_series = db.session.execute(
            db.select(Series).where(Series.author_id == current_user.id).order_by(Series.id.desc())
        ).scalars().all()
        form.series_id.choices = [(0, "— None (Standalone Post) —")] + [(s.id, s.title) for s in user_series]
        if form.validate_on_submit():
            body_text = form.body.data or ""
            word_count = len(body_text.split())
            read_time = max(1, math.ceil(word_count / 200))
            resolved_series_id, resolved_series_order = _resolve_post_series(form, current_user.id)
            new_post = BlogPost(
                title=form.title.data,
                slug=generate_unique_post_slug(form.title.data, db, BlogPost),
                subtitle=form.subtitle.data,
                body=body_text,
                img_url=form.img_url.data,
                author=current_user,
                date=date.today().strftime("%B %d, %Y"),
                read_time=read_time,
                category_id=form.category.data,
                series_id=resolved_series_id,
                series_order=resolved_series_order,
            )
            db.session.add(new_post)
            selected_tags = db.session.execute(db.select(Tag).where(Tag.id.in_(form.tags.data))).scalars().all()
            new_post.tags = selected_tags
            db.session.flush()
            notify_followers_of_post(db, UserFollow, Notification, author=current_user, post=new_post)

            db.session.commit()
            return redirect(url_for("get_all_posts"))

        return render_template("make-post.html", form=form, logged_in=current_user.is_authenticated)

    @app.route("/edit-post/<int:post_id>", methods=["GET", "POST"])
    @login_required
    def edit_post(post_id):
        post = db.get_or_404(BlogPost, post_id)
        if not (current_user.is_admin or post.author_id == current_user.id):
            abort(403)

        edit_form = CreatePostForm(
            title=post.title,
            subtitle=post.subtitle,
            img_url=post.img_url,
            body=post.body,
            category=post.category_id,
            tags=[t.id for t in post.tags],
            series_id=post.series_id or 0,
            series_order=post.series_order,
        )
        edit_form.category.choices = [
            (c.id, c.name)
            for c in db.session.execute(db.select(Category)).scalars().all()
        ]
        edit_form.tags.choices = [
            (t.id, t.name)
            for t in db.session.execute(db.select(Tag)).scalars().all()
        ]
        series_query = db.select(Series).order_by(Series.id.desc())
        if not current_user.is_admin:
            series_query = series_query.where(Series.author_id == post.author_id)
        avail_series = db.session.execute(series_query).scalars().all()
        edit_form.series_id.choices = [(0, "— None (Standalone Post) —")] + [(s.id, s.title) for s in avail_series]

        if edit_form.validate_on_submit():
            if post.title != edit_form.title.data or not post.slug:
                post.slug = generate_unique_post_slug(edit_form.title.data, db, BlogPost, exclude_post_id=post.id)
            post.title = edit_form.title.data
            post.subtitle = edit_form.subtitle.data
            post.img_url = edit_form.img_url.data
            post.body = edit_form.body.data
            post.category_id = edit_form.category.data
            resolved_series_id, resolved_series_order = _resolve_post_series(edit_form, post.author_id)
            post.series_id = resolved_series_id
            post.series_order = resolved_series_order

            selected_tags = db.session.execute(
                db.select(Tag).where(Tag.id.in_(edit_form.tags.data))
            ).scalars().all()
            post.tags = selected_tags
            db.session.commit()
            return redirect(url_for("show_post", slug=post.slug))
        return render_template("make-post.html", form=edit_form, is_edit=True, logged_in=current_user.is_authenticated)

    @app.route("/delete/<int:post_id>", methods=["POST"])
    @login_required
    def delete_post(post_id):
        post_to_delete = db.get_or_404(BlogPost, post_id)
        if not (current_user.is_admin or post_to_delete.author_id == current_user.id):
            abort(403)
        db.session.delete(post_to_delete)
        db.session.commit()

        return redirect(url_for('get_all_posts'))

    @app.route("/api/following-feed")
    def api_following_feed():
        """Return latest 3 posts from authors the current user follows (deferred client fetch)."""
        if not current_user.is_authenticated:
            return jsonify({"items": [], "has_following": False})
        following_ids = db.session.execute(
            db.select(UserFollow.following_id).where(UserFollow.follower_id == current_user.id)
        ).scalars().all()
        if not following_ids:
            return jsonify({"items": [], "has_following": False})
        posts = db.session.execute(
            db.select(BlogPost)
            .options(selectinload(BlogPost.author), selectinload(BlogPost.category))
            .where(BlogPost.author_id.in_(following_ids))
            .order_by(BlogPost.id.desc())
            .limit(3)
        ).scalars().all()
        return jsonify({
            "has_following": True,
            "items": [
                {
                    "title": p.title,
                    "subtitle": p.subtitle or "",
                    "slug": p.slug,
                    "author_username": p.author.username,
                    "category": p.category.name if p.category else "",
                    "read_time": p.read_time,
                    "date": p.date,
                }
                for p in posts
            ],
        })

    @app.route("/api/post/<int:post_id>/view", methods=["POST"])
    @limiter.limit("30 per minute")
    def record_post_view(post_id):
        """Increment post view count with session + optional Redis deduplication."""
        post = db.session.get(BlogPost, post_id)
        if not post:
            abort(404)

        viewed = session.get("viewed_posts", [])
        if post_id in viewed:
            return jsonify({"view_count": post.view_count, "counted": False})

        should_count = True
        viewer_key = f"u:{current_user.id}" if current_user.is_authenticated else f"ip:{request.remote_addr or 'anon'}"
        try:
            if not redis_client.set(f"view:{post_id}:{viewer_key}", "1", ex=3600, nx=True):
                should_count = False
        except Exception:
            pass

        viewed = (viewed + [post_id])[-100:]
        session["viewed_posts"] = viewed

        if should_count:
            db.session.execute(
                db.update(BlogPost)
                .where(BlogPost.id == post_id)
                .values(view_count=BlogPost.view_count + 1)
            )
            db.session.commit()
            db.session.refresh(post)

        return jsonify({"view_count": post.view_count, "counted": should_count})
