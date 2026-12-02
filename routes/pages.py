from datetime import datetime
from flask import render_template, redirect, url_for, flash, request, send_from_directory, jsonify, make_response
from flask_login import current_user

from extensions import db, limiter
from forms import ContactForm
from models import BlogPost
from utils import send_contact_email


def register_page_routes(app) -> None:
    @app.route('/favicon.ico')
    def favicon():
        return redirect(url_for('static', filename='assets/favicon.ico'), code=301)

    @app.route('/google7b0cbf552929cd5a.html')
    def google_verification_file():
        return send_from_directory('.', 'google7b0cbf552929cd5a.html')

    @app.route("/about")
    def about():
        return render_template("about.html", logged_in=current_user.is_authenticated)

    @app.route("/contact", methods=["GET", "POST"])
    @limiter.limit("5 per minute")
    def contact():
        form = ContactForm()
        if form.validate_on_submit():
            name = form.name.data.strip()
            email = form.email.data.strip()
            phone = form.phone.data.strip()
            message = form.message.data.strip()

            ok, err = send_contact_email(name, email, phone, message)
            if ok:
                flash("Your message has been sent successfully! We'll get back to you soon.", "success")
                return redirect(url_for("contact"))
            else:
                flash(f"Could not send message. {err}", "error")
                return render_template("contact.html", form=form, logged_in=current_user.is_authenticated, msg_sent=False)

        return render_template("contact.html", form=form, logged_in=current_user.is_authenticated, msg_sent=False)

    @app.route('/sitemap.xml')
    def sitemap():
        """Generate sitemap.xml dynamically from database"""
        xml = '<?xml version="1.0" encoding="UTF-8"?>\n'
        xml += '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'

        xml += '  <url>\n'
        xml += '    <loc>https://blogpy.vercel.app/</loc>\n'
        xml += f'    <lastmod>{datetime.now().strftime("%Y-%m-%d")}</lastmod>\n'
        xml += '    <changefreq>weekly</changefreq>\n'
        xml += '    <priority>1.0</priority>\n'
        xml += '  </url>\n'

        static_pages = [
            ('/all-posts', 'weekly', '0.9'),
            ('/about', 'monthly', '0.8'),
            ('/contact', 'monthly', '0.7'),
        ]

        for path, freq, priority in static_pages:
            xml += '  <url>\n'
            xml += f'    <loc>https://blogpy.vercel.app{path}</loc>\n'
            xml += f'    <lastmod>{datetime.now().strftime("%Y-%m-%d")}</lastmod>\n'
            xml += f'    <changefreq>{freq}</changefreq>\n'
            xml += f'    <priority>{priority}</priority>\n'
            xml += '  </url>\n'

        posts = db.session.execute(db.select(BlogPost).order_by(BlogPost.id.desc())).scalars().all()
        for post in posts:
            xml += '  <url>\n'
            xml += f'    <loc>https://blogpy.vercel.app/post/{post.slug}</loc>\n'
            xml += f'    <lastmod>{datetime.now().strftime("%Y-%m-%d")}</lastmod>\n'
            xml += '    <changefreq>weekly</changefreq>\n'
            xml += '    <priority>0.8</priority>\n'
            xml += '  </url>\n'

        xml += '</urlset>'

        response = make_response(xml)
        response.headers['Content-Type'] = 'application/xml'
        response.headers['Content-Disposition'] = 'inline'
        return response

    @app.errorhandler(404)
    def page_not_found(e):
        return render_template("404.html", logged_in=current_user.is_authenticated), 404

    @app.errorhandler(500)
    def internal_server_error(e):
        return render_template("500.html", logged_in=current_user.is_authenticated), 500

    @app.errorhandler(403)
    def forbidden(e):
        return render_template("404.html", logged_in=current_user.is_authenticated), 403

    @app.route('/too-many-requests')
    def too_many_requests_page():
        return render_template("429.html", logged_in=current_user.is_authenticated), 429

    @app.errorhandler(429)
    def ratelimit_handler(e):
        if request.headers.get('X-Requested-With') == 'XMLHttpRequest':
            return jsonify({"error": "rate_limited", "message": "Too many requests. Please wait and try again."}), 429
        return render_template("429.html", logged_in=current_user.is_authenticated), 429
