from flask import Blueprint, redirect, render_template, url_for

from app.models import Project, Course, Service, Testimonial, Product

bp = Blueprint("main", __name__)


@bp.route("/")
def index():
    featured_projects = (
        Project.query.filter_by(published=True, featured=True)
        .order_by(Project.display_order)
        .limit(6)
        .all()
    )
    featured_courses = (
        Course.query.filter_by(published=True, featured=True)
        .limit(6)
        .all()
    )
    services = Service.query.filter_by(published=True).order_by(Service.display_order).all()
    testimonials = (
        Testimonial.query.filter_by(approved=True, featured=True)
        .order_by(Testimonial.display_order)
        .all()
    )
    return render_template(
        "home/index.html",
        projects=featured_projects,
        courses=featured_courses,
        services=services,
        testimonials=testimonials,
    )


@bp.route("/about")
def about():
    return render_template("home/about.html")


@bp.route("/robots.txt")
def robots():
    from flask import Response, current_app
    lines = [
        "User-agent: *",
        "Disallow: /dashboard/",
        "Disallow: /account/",
        "Disallow: /admin/",
        "Disallow: /payments/",
        f"Sitemap: {current_app.config['SITE_URL']}/sitemap.xml",
    ]
    return Response("\n".join(lines), mimetype="text/plain")


@bp.route("/favicon.ico")
def favicon():
    """
    Browsers, feed readers and search engines ask for /favicon.ico by name,
    whatever the page's <link rel="icon"> says. Serve the brand icon there
    rather than a 404 on every first visit.
    """
    from flask import current_app, send_from_directory
    return send_from_directory(
        f"{current_app.static_folder}/images/brand", "favicon.ico",
        mimetype="image/vnd.microsoft.icon", max_age=60 * 60 * 24 * 30,
    )


@bp.route("/login")
def login_alias():
    """People type /login; the page lives at /auth/login."""
    from flask import redirect, request, url_for
    return redirect(url_for("auth.login", **request.args), code=301)


@bp.route("/register")
def register_alias():
    from flask import redirect, request, url_for
    return redirect(url_for("auth.register", **request.args), code=301)


@bp.route("/sitemap.xml")
def sitemap():
    from flask import Response, current_app, url_for

    urls = [
        url_for("main.index"),
        url_for("projects.index"),
        url_for("products.index"),
        url_for("courses.index"),
        url_for("services.index"),
        url_for("blog.index"),
        url_for("instagram.index"),
        url_for("main.about"),
        url_for("contact.index"),
        url_for("legal.privacy"),
        url_for("legal.privacy_jswm_abbreviator"),
        url_for("legal.privacy_naija_current_affairs"),
        url_for("legal.cookies"),
        url_for("legal.terms"),
        url_for("legal.refunds"),
    ]
    urls += [
        url_for("products.detail", slug=slug)
        for (slug,) in Product.query.with_entities(Product.slug)
        .filter_by(published=True)
        .order_by(Product.display_order)
        .all()
    ]

    xml_items = "".join(
        f"<url><loc>{current_app.config['SITE_URL']}{u}</loc></url>" for u in urls
    )
    xml = f'<?xml version="1.0" encoding="UTF-8"?>' \
          f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{xml_items}</urlset>'
    return Response(xml, mimetype="application/xml")


# Addresses people guess for pages that live elsewhere. Permanent, so search
# engines and old links settle on the real page.
@bp.route("/about/team")
def about_team():
    return redirect(url_for("main.about"), code=301)


@bp.route("/about/contact")
def about_contact():
    return redirect(url_for("contact.index"), code=301)


@bp.route("/auth")
def auth_root():
    return redirect(url_for("auth.login"), code=301)


@bp.route("/favicon.png")
def favicon_png():
    """Some apps and crawlers ask for /favicon.png rather than /favicon.ico."""
    from flask import current_app, send_from_directory
    return send_from_directory(
        f"{current_app.static_folder}/images/brand", "favicon-32x32.png",
        mimetype="image/png", max_age=60 * 60 * 24 * 30,
    )
