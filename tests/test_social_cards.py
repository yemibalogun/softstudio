"""Shared links get a picture every network will show (app/social_cards.py)."""
import io
import os
import re
import uuid

import pytest
from PIL import Image

from app.models import Product
from app.social_cards import MAX_BYTES, social_card
from app.seo import site_base_url


@pytest.fixture()
def uploads(app, tmp_path):
    app.config["UPLOAD_FOLDER"] = str(tmp_path)  # never the real uploads folder
    return tmp_path


def _meta(html: str, key: str) -> str | None:
    found = re.search(rf'<meta (?:property|name)="{re.escape(key)}" content="([^"]*)"', html)
    return found.group(1) if found else None


def _upload(uploads, size, *, noisy=False, fmt="PNG", ext="png") -> str:
    """Write an image under uploads/products/ and return its site path."""
    image = Image.effect_noise(size, 90).convert("RGB") if noisy else Image.new("RGB", size, (30, 90, 160))
    name = f"{uuid.uuid4().hex}.{ext}"
    os.makedirs(uploads / "products", exist_ok=True)
    image.save(uploads / "products" / name, fmt)
    return f"/static/images/uploads/products/{name}"


def _product(db, image: str | None) -> Product:
    item = Product(title="Card test", slug=f"card-test-{uuid.uuid4().hex[:6]}", short_description="A product.",
                   image=image, published=True)
    db.session.add(item)
    db.session.commit()
    return item


def _card_file(uploads, url: str):
    name = url.rsplit("/", 1)[-1]
    return uploads / "og" / name


def test_default_card_is_used_as_is_with_its_size_declared(client, app):
    html = client.get("/").get_data(as_text=True)
    assert _meta(html, "og:image") == f"{app.config['SITE_URL'].rstrip('/')}/static/images/brand/og-default.png"
    assert (_meta(html, "og:image:width"), _meta(html, "og:image:height")) == ("1200", "630")
    assert _meta(html, "og:image:type") == "image/png"
    assert _meta(html, "twitter:image") == _meta(html, "og:image")


def test_a_heavy_square_upload_gets_a_wide_light_card(client, db, uploads):
    product = _product(db, _upload(uploads, (1080, 1080), noisy=True))
    assert os.path.getsize(uploads / product.image.split("/uploads/", 1)[1]) > MAX_BYTES

    html = client.get(f"/products/{product.slug}").get_data(as_text=True)
    url = _meta(html, "og:image")
    assert re.fullmatch(r"https?://[^/]+/static/images/uploads/og/[0-9a-f]{32}\.jpg", url)
    assert (_meta(html, "og:image:width"), _meta(html, "og:image:height"), _meta(html, "og:image:type")) == ("1200", "630", "image/jpeg")
    assert _meta(html, "twitter:image") == url

    data = _card_file(uploads, url).read_bytes()
    assert len(data) <= MAX_BYTES
    with Image.open(io.BytesIO(data)) as card:
        assert (card.format, card.size) == ("JPEG", (1200, 630))


def test_the_card_is_made_once_and_remade_when_the_image_changes(client, db, uploads):
    product = _product(db, _upload(uploads, (1440, 900)))
    first = _meta(client.get(f"/products/{product.slug}").get_data(as_text=True), "og:image")
    made = _card_file(uploads, first).stat().st_mtime_ns

    assert _meta(client.get(f"/products/{product.slug}").get_data(as_text=True), "og:image") == first
    assert _card_file(uploads, first).stat().st_mtime_ns == made

    source = uploads / product.image.split("/uploads/", 1)[1]
    Image.new("RGB", (1440, 900), (200, 40, 40)).save(source, "PNG")
    os.utime(source, ns=(made + 10**9, made + 10**9))
    assert _meta(client.get(f"/products/{product.slug}").get_data(as_text=True), "og:image") != first


def test_a_light_wide_upload_is_used_as_it_is(client, db, uploads):
    product = _product(db, _upload(uploads, (2400, 1260)))
    html = client.get(f"/products/{product.slug}").get_data(as_text=True)
    assert _meta(html, "og:image").endswith(product.image)
    assert (_meta(html, "og:image:width"), _meta(html, "og:image:height")) == ("2400", "1260")
    assert not (uploads / "og").exists()


def test_the_focused_landing_page_gets_the_same_card(client, db, uploads):
    product = _product(db, _upload(uploads, (1080, 1080), noisy=True))
    product.landing_page = True
    db.session.commit()
    html = client.get(f"/products/{product.slug}").get_data(as_text=True)
    assert "/static/images/uploads/og/" in _meta(html, "og:image")
    assert _meta(html, "og:image:width") == "1200"
    assert _meta(html, "twitter:image") == _meta(html, "og:image")


@pytest.mark.parametrize("url", [
    "https://images.example.com/picture.png",              # not ours
    "/static/images/../../config.py",                       # outside the image folders
    "/static/images/uploads/../../../etc/passwd",
    "/static/images/brand/does-not-exist.png",
    "/static/css/app.css",
])
def test_anything_but_our_own_image_passes_through_untouched(app, uploads, url):
    with app.test_request_context():
        card = social_card(url)
    assert card.width is None
    assert card.url == (url if url.startswith("http") else f"{site_base_url_for(app)}{url}")
    assert not (uploads / "og").exists()


def site_base_url_for(app):
    with app.app_context():
        return site_base_url()


def test_a_broken_image_file_never_breaks_the_page(client, db, uploads):
    path = _upload(uploads, (1080, 1080))
    (uploads / path.split("/uploads/", 1)[1]).write_bytes(b"not an image at all")
    product = _product(db, path)
    response = client.get(f"/products/{product.slug}")
    assert response.status_code == 200
    html = response.get_data(as_text=True)
    assert _meta(html, "og:image").endswith(path)
    assert _meta(html, "og:image:width") is None
