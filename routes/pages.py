from datetime import datetime
from xml.sax.saxutils import escape as xml_escape
from flask import render_template, redirect, url_for, flash, request, send_from_directory, jsonify, make_response
from flask_login import current_user
from sqlalchemy.orm import selectinload

from extensions import db, limiter
from forms import ContactForm
from models import BlogPost, CommunityPost, User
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
            ('/community', 'daily', '0.9'),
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
            xml += f'    <loc>https://blogpy.vercel.app/post/{xml_escape(post.slug)}</loc>\n'
            xml += f'    <lastmod>{datetime.now().strftime("%Y-%m-%d")}</lastmod>\n'
            xml += '    <changefreq>weekly</changefreq>\n'
            xml += '    <priority>0.8</priority>\n'
            xml += '  </url>\n'

        cposts = db.session.execute(db.select(CommunityPost).order_by(CommunityPost.id.desc()).limit(100)).scalars().all()
        for cp in cposts:
            xml += '  <url>\n'
            xml += f'    <loc>https://blogpy.vercel.app/community/{cp.id}</loc>\n'
            xml += f'    <lastmod>{cp.created_at.strftime("%Y-%m-%d")}</lastmod>\n'
            xml += '    <changefreq>weekly</changefreq>\n'
            xml += '    <priority>0.6</priority>\n'
            xml += '  </url>\n'

        users = db.session.execute(db.select(User).order_by(User.id.asc())).scalars().all()
        for u in users:
            xml += '  <url>\n'
            xml += f'    <loc>https://blogpy.vercel.app/{xml_escape(u.username)}</loc>\n'
            xml += '    <changefreq>weekly</changefreq>\n'
            xml += '    <priority>0.5</priority>\n'
            xml += '  </url>\n'

        xml += '</urlset>'

        response = make_response(xml)
        response.headers['Content-Type'] = 'application/xml'
        response.headers['Content-Disposition'] = 'inline'
        return response

    @app.route('/robots.txt')
    @limiter.exempt
    def robots_txt():
        lines = [
            "User-agent: *",
            "Allow: /",
            "Disallow: /login",
            "Disallow: /register",
            "Disallow: /forgot-password",
            "Disallow: /reset-password",
            "Disallow: /verify-otp",
            "Disallow: /profile",
            "Disallow: /edit-profile",
            "Disallow: /new-post",
            "Disallow: /edit-post",
            "Disallow: /api/",
            "",
            "Sitemap: https://blogpy.vercel.app/sitemap.xml",
        ]
        response = make_response("\n".join(lines) + "\n")
        response.headers["Content-Type"] = "text/plain; charset=utf-8"
        return response

    @app.route('/feed.xml')
    @limiter.exempt
    def rss_feed():
        posts = db.session.execute(
            db.select(BlogPost)
            .options(selectinload(BlogPost.author), selectinload(BlogPost.category))
            .order_by(BlogPost.id.desc())
            .limit(25)
        ).scalars().all()

        items_xml = []
        for p in posts:
            post_url = f"https://blogpy.vercel.app/post/{xml_escape(p.slug)}"
            cat_xml = f"<category>{xml_escape(p.category.name)}</category>" if p.category else ""
            author_name = xml_escape(p.author.name if p.author else "BlogPy")
            items_xml.append(
                "    <item>\n"
                f"      <title>{xml_escape(p.title)}</title>\n"
                f"      <link>{post_url}</link>\n"
                f"      <guid isPermaLink=\"true\">{post_url}</guid>\n"
                f"      <description>{xml_escape(p.subtitle or '')}</description>\n"
                f"      <dc:creator>{author_name}</dc:creator>\n"
                f"      {cat_xml}\n"
                "    </item>"
            )

        rss_xml = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0" xmlns:dc="http://purl.org/dc/elements/1.1/" xmlns:atom="http://www.w3.org/2005/Atom">\n'
            "  <channel>\n"
            "    <title>BlogPy | Tech Articles &amp; Engineering Guides</title>\n"
            "    <link>https://blogpy.vercel.app/</link>\n"
            "    <description>Honest writing about code, AI, design systems, and web development.</description>\n"
            "    <language>en-us</language>\n"
            '    <atom:link href="https://blogpy.vercel.app/feed.xml" rel="self" type="application/rss+xml" />\n'
            + "\n".join(items_xml)
            + "\n  </channel>\n</rss>\n"
        )
        response = make_response(rss_xml)
        response.headers["Content-Type"] = "application/rss+xml; charset=utf-8"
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
