from flask import abort, render_template, redirect, url_for, flash
from flask_login import current_user, login_required
from flask_wtf.csrf import generate_csrf
from sqlalchemy import func

from extensions import db
from forms import ProfileForm
from models import BlogPost, User
from utils import RESERVED_USERNAMES


def register_profile_routes(app) -> None:
    @app.route('/profile')
    @login_required
    def profile():
        return render_template(
            'profile.html',
            logged_in=current_user.is_authenticated,
            user=current_user,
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

        return render_template(
            'public_profile.html',
            profile_user=profile_user,
            posts=posts,
            post_count=len(posts),
            logged_in=current_user.is_authenticated,
        )
