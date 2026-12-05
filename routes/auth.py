from flask import render_template, redirect, url_for, flash, request, session
from flask_login import login_user, current_user, logout_user
from sqlalchemy import func
from werkzeug.security import generate_password_hash, check_password_hash

from extensions import db, limiter
from forms import RegisterForm, LoginForm, reset_emailForm, OTP_Form, Password_Form
from models import User
from utils import generate_otp, verify_otp, send_otp


def register_auth_routes(app) -> None:
    @app.route('/register', methods=["GET", "POST"])
    @limiter.limit("15 per minute")
    def register():
        form = RegisterForm()
        if form.validate_on_submit():
            email = form.email.data
            username = form.username.data.strip().lower()

            existing_email = db.session.execute(
                db.select(User).where(User.email == email)
            ).scalar()
            if existing_email:
                flash("You've already signed up with that email, log in instead!")
                return redirect(url_for('login'))

            existing_username = db.session.execute(
                db.select(User).where(func.lower(User.username) == username)
            ).scalar()
            if existing_username:
                form.username.errors.append("That username is already taken. Please choose another.")
                return render_template("register.html", form=form, logged_in=current_user.is_authenticated)

            hash_and_salted_pass = generate_password_hash(
                form.password.data,
                method='pbkdf2:sha256',
                salt_length=8,
            )

            new_user = User(
                email=email,
                password=hash_and_salted_pass,
                name=form.name.data,
                username=username,
            )
            db.session.add(new_user)
            db.session.commit()

            login_user(new_user)
            return redirect(url_for('get_all_posts'))

        return render_template("register.html", form=form, logged_in=current_user.is_authenticated)

    @app.route('/login', methods=["GET", "POST"])
    @limiter.limit("15 per minute")
    def login():
        form = LoginForm()
        if form.validate_on_submit():
            email = form.email.data
            password = form.password.data
            result = db.session.execute(db.select(User).where(User.email == email))
            user = result.scalar()
            if not user:
                flash("That email does not exist, please try again.")
                return redirect(url_for('login'))
            elif not check_password_hash(user.password, password):
                flash("Password incorrect, please try again.")
                return redirect(url_for('login'))
            else:
                login_user(user)
                return redirect(url_for('get_all_posts', logged_in=True))

        return render_template("login.html", form=form, logged_in=current_user.is_authenticated)

    @app.route('/forgot-password', methods=["GET", "POST"])
    @limiter.limit("5 per minute,20 per hour")
    def forgot_pass():
        form = reset_emailForm()
        if form.validate_on_submit():
            email = form.email.data
            otp = generate_otp(email)
            if otp is None:
                flash("OTP service is temporarily unavailable. Please try again later.", "danger")
                return redirect(url_for('forgot_pass'))
            send_otp(user_email=email, otp=otp)
            flash("An OTP has been sent to your email.", "info")
            return redirect(url_for('verify_otp_route', email=email))
        return render_template("forgot_password.html", form=form)

    @app.route('/verify-password', methods=["GET", "POST"])
    @limiter.limit("5 per minute,20 per hour")
    def verify_otp_route():
        email = request.args.get('email')
        if not email:
            flash("Missing email for OTP verification.", "danger")
            return redirect(url_for('forgot_pass'))
        form = OTP_Form()
        if form.validate_on_submit():
            user_otp = form.otp.data
            if verify_otp(email=email, user_otp=user_otp):
                session['reset_email'] = email
                flash("OTP verified. Please reset your password.", "success")
                return redirect(url_for('reset_password', email=email))
            else:
                flash("Invalid or expired OTP. Please try again.", "danger")
                return redirect(url_for('verify_otp_route', email=email))
        return render_template("verify_otp.html", form=form, email=email)

    @app.route('/reset-password', methods=["GET", "POST"])
    @limiter.limit("5 per minute,20 per hour")
    def reset_password():
        email = request.args.get('email')
        # Only allow if session['reset_email'] matches
        if not email or session.get('reset_email') != email:
            flash("Unauthorized or expired password reset link. Please try again.", "danger")
            return redirect(url_for('forgot_pass'))
        form = Password_Form()
        user = db.session.execute(db.select(User).where(User.email == email)).scalar_one_or_none()
        if not user:
            flash("User not found.", "danger")
            return redirect(url_for('login'))
        if form.validate_on_submit():
            hash_and_salted_pass = generate_password_hash(
                form.new_pass.data,
                method='pbkdf2:sha256',
                salt_length=8,
            )
            user.password = hash_and_salted_pass
            db.session.commit()
            session.pop('reset_email', None)
            flash("Password updated successfully. Please log in.", "success")
            return redirect(url_for('login'))
        return render_template("reset_password.html", form=form)

    @app.route('/logout')
    def logout():
        logout_user()
        return redirect(url_for('get_all_posts'))
