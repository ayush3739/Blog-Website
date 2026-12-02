from datetime import datetime
from flask import abort, redirect, url_for, flash, request, jsonify
from flask_login import current_user
from sqlalchemy import func

from extensions import db, limiter
from forms import newsletterForm
from models import BlogPost, Like, BookMark, NewsletterSubs


def register_interaction_routes(app) -> None:
    @app.route("/like/<int:post_id>", methods=["POST"])
    @limiter.limit("5 per minute")
    def like_toggle(post_id):
        if not current_user.is_authenticated:
            flash("You need to login to like posts.")
            return redirect(url_for('show_post_by_id', post_id=post_id))
        user_id = current_user.id

        is_ajax = request.headers.get('X-Requested-With') == "XMLHttpRequest"
        post = db.session.get(BlogPost, post_id)
        if not post:
            abort(404)

        like = Like.query.filter_by(user_id=user_id, post_id=post_id).first()
        if like:
            db.session.delete(like)
            liked = False
        else:
            like = Like(user_id=user_id, post_id=post_id)
            db.session.add(like)
            liked = True

        # Flush toggle first, then derive count from source of truth to avoid race drift.
        db.session.flush()
        actual_like_count = db.session.execute(
            db.select(func.count()).select_from(Like).where(Like.post_id == post_id)
        ).scalar_one()
        post.like_count = max(0, int(actual_like_count))
        db.session.commit()

        like_count = post.like_count

        if is_ajax:
            return jsonify({"like_count": like_count, "liked": liked})
        return redirect(url_for('show_post', slug=post.slug))

    @app.route("/bookmark/<int:post_id>", methods=["POST"])
    @limiter.limit("5 per minute")
    def bookmark_toggle(post_id):
        if not current_user.is_authenticated:
            flash("You need to login to bookmark posts.")
            return redirect(url_for('show_post_by_id', post_id=post_id))
        user_id = current_user.id

        is_ajax = request.headers.get('X-Requested-With') == 'XMLHttpRequest'
        bookmark = BookMark.query.filter_by(user_id=user_id, post_id=post_id).first()
        if bookmark:
            db.session.delete(bookmark)
            bookmarked = False
        else:
            book_mark = BookMark(user_id=user_id, post_id=post_id)
            db.session.add(book_mark)
            bookmarked = True
        db.session.commit()

        if is_ajax:
            return jsonify({"bookmarked": bookmarked})
        return redirect(url_for('show_post_by_id', post_id=post_id))

    @app.route('/newsletter-subs', methods=["POST"])
    @limiter.limit('5 per minute')
    def news_subscriber():
        form = newsletterForm()
        if form.validate_on_submit():
            existing = db.session.execute(
                db.select(NewsletterSubs).where(NewsletterSubs.email == form.email.data)
            ).scalar_one_or_none()
            if existing:
                flash("This email is already subscribed.", "warning")
                return redirect(request.referrer or url_for('get_all_posts'))
            news = NewsletterSubs(
                email=form.email.data,
                date_subscribed=datetime.utcnow(),
            )
            db.session.add(news)
            db.session.commit()
            flash("You have Subscribed to the Newsletter", "success")
            return redirect(request.referrer or url_for('get_all_posts'))
        flash("Invalid email address.", "danger")
        return redirect(request.referrer or url_for('get_all_posts'))
