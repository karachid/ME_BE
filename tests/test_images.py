import io
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path

import pytest
from PIL import Image

from models import Item
from models.db import db
from utils import fetch
from utils.fetch import FetchError, fetch_image_bytes
from utils.images import MAX_BYTES, ImageError, process_image


def make_image(width=1600, height=900, fmt="JPEG", mode="RGB", exif=None, color=(200, 80, 40)):
    image = Image.new(mode, (width, height), color if mode == "RGB" else None)
    buffer = io.BytesIO()
    kwargs = {"exif": exif} if exif is not None else {}
    image.save(buffer, format=fmt, **kwargs)
    return buffer.getvalue()


def webp_size(data):
    with Image.open(io.BytesIO(data)) as im:
        assert im.format == "WEBP"
        return im.size


# ===================== image processing =====================


def test_resizes_to_two_webp_widths_keeping_ratio():
    out = process_image(make_image(1600, 900))
    assert set(out) == {400, 800}
    assert webp_size(out[800]) == (800, 450)
    assert webp_size(out[400]) == (400, 225)


def test_small_images_are_never_upscaled():
    out = process_image(make_image(300, 200))
    assert webp_size(out[800]) == (300, 200) and webp_size(out[400]) == (300, 200)


def test_png_with_transparency_and_gif_are_accepted():
    png = make_image(200, 200, fmt="PNG", mode="RGBA")
    assert webp_size(process_image(png)[400]) == (200, 200)
    assert webp_size(process_image(make_image(100, 100, fmt="GIF", mode="RGB"))[400]) == (100, 100)


def test_phone_rotation_is_applied_and_metadata_is_stripped():
    exif = Image.Exif()
    exif[0x0112] = 6  # "rotate 90 degrees": how phones store portrait shots
    exif[0x010F] = "SecretCameraMaker"
    out = process_image(make_image(300, 100, exif=exif))
    assert webp_size(out[800]) == (100, 300)  # now portrait
    with Image.open(io.BytesIO(out[800])) as result:
        assert len(result.getexif()) == 0
    assert b"SecretCameraMaker" not in out[800]


@pytest.mark.parametrize(
    "payload",
    [b"", b"just some text", b"<svg xmlns='http://www.w3.org/2000/svg'><script>alert(1)</script></svg>", b"%PDF-1.4 fake"],
)
def test_non_images_are_rejected(payload):
    with pytest.raises(ImageError):
        process_image(payload)


def test_truncated_image_is_rejected():
    with pytest.raises(ImageError):
        process_image(make_image(800, 800)[:300])


def test_too_many_bytes_is_rejected():
    with pytest.raises(ImageError):
        process_image(b"\xff\xd8" + b"0" * (MAX_BYTES + 1))


def test_pixel_bomb_is_rejected_before_decoding():
    # 7000 x 7000 = 49 million pixels, but tiny on disk because it is one flat colour.
    bomb = make_image(7000, 7000, fmt="PNG", mode="L", color=None)
    assert len(bomb) < 1_000_000
    with pytest.raises(ImageError):
        process_image(bomb)


# ===================== upload endpoint =====================


def post_file(client, auth, item_id, data, name="photo.jpg"):
    return client.post(
        f"/admin/items/{item_id}/image",
        data={"file": (io.BytesIO(data), name)},
        headers=auth,
        content_type="multipart/form-data",
    )


def stored_files(app):
    root = Path(app.config["UPLOAD_DIR"])
    return sorted(p.relative_to(root).as_posix() for p in root.rglob("*.webp")) if root.exists() else []


def test_upload_requires_login_and_ownership(client, auth, app):
    item_id = app.ids["a"]["item"]
    assert client.post(f"/admin/items/{item_id}/image").status_code == 401
    other = post_file(client, auth, app.ids["b"]["item"], make_image())
    assert other.status_code == 404
    assert stored_files(app) == []


def test_upload_stores_resized_copies_and_returns_our_urls(client, auth, app):
    item_id = app.ids["a"]["item"]
    res = post_file(client, auth, item_id, make_image())
    assert res.status_code == 200
    item = res.get_json()["item"]

    rid = app.ids["a"]["restaurant"]
    assert item["image_hosted"] is True
    assert item["image_url"].startswith(f"/media/restaurants/{rid}/items/")
    assert item["image_url"].endswith("-800.webp") and item["image_thumb_url"].endswith("-400.webp")
    assert len(stored_files(app)) == 2


def test_uploaded_photo_is_served_with_long_cache_and_safe_headers(client, auth, app):
    item = post_file(client, auth, app.ids["a"]["item"], make_image()).get_json()["item"]
    res = client.get(item["image_thumb_url"])
    assert res.status_code == 200 and res.mimetype == "image/webp"
    assert "immutable" in res.headers["Cache-Control"] and "max-age=31536000" in res.headers["Cache-Control"]
    assert res.headers["X-Content-Type-Options"] == "nosniff"
    assert webp_size(res.data) == (400, 225)


def test_media_route_cannot_read_other_files(client, auth, app):
    post_file(client, auth, app.ids["a"]["item"], make_image())
    assert client.get("/media/../app.py").status_code == 404
    assert client.get("/media/%2e%2e/%2e%2e/app.py").status_code == 404
    assert client.get("/media/restaurants/1/items/x.txt").status_code == 404  # only .webp
    assert client.get("/media/restaurants/1/items/missing.webp").status_code == 404


def test_upload_rejects_bad_input_and_changes_nothing(client, auth, app):
    item_id = app.ids["a"]["item"]
    assert client.post(f"/admin/items/{item_id}/image", headers=auth).status_code == 400  # no file
    assert post_file(client, auth, item_id, b"not an image", "evil.jpg").status_code == 400
    assert post_file(client, auth, item_id, b"<svg></svg>", "evil.svg").status_code == 400
    assert stored_files(app) == []
    assert client.get("/admin/items/allitems", headers=auth).get_json()[0]["image_hosted"] is False


def test_replacing_a_photo_deletes_the_old_files(client, auth, app):
    item_id = app.ids["a"]["item"]
    first = post_file(client, auth, item_id, make_image()).get_json()["item"]["image_url"]
    second = post_file(client, auth, item_id, make_image(color=(1, 2, 3))).get_json()["item"]["image_url"]
    assert first != second  # new name = new URL, so caches never serve a stale photo
    assert len(stored_files(app)) == 2
    assert client.get(first).status_code == 404 and client.get(second).status_code == 200


def test_removing_a_photo_and_deleting_the_item_clean_up_files(client, auth, app):
    item_id = app.ids["a"]["item"]
    post_file(client, auth, item_id, make_image())
    res = client.delete(f"/admin/items/{item_id}/image", headers=auth)
    assert res.get_json()["item"]["image_url"] is None and stored_files(app) == []

    post_file(client, auth, item_id, make_image())
    assert len(stored_files(app)) == 2
    client.delete(f"/admin/items/delete/{item_id}", headers=auth)
    assert stored_files(app) == []


def test_hosted_photo_reaches_the_public_menu_and_the_quality_score(client, auth, app):
    post_file(client, auth, app.ids["a"]["item"], make_image())
    rid = app.ids["a"]["restaurant"]
    item = client.get(f"/api/restaurants/{rid}/menu/full").get_json()["categories"][0]["subcategories"][0]["items"][0]
    assert item["image_url"].endswith("-800.webp") and item["image_thumb_url"].endswith("-400.webp")
    assert "image_key" not in item
    assert client.get("/admin/stats", headers=auth).get_json()["health"]["missing_image"] == 0


def test_legacy_external_link_is_still_shown_and_counts_as_a_photo(client, auth, app):
    with app.app_context():
        db.session.get(Item, app.ids["a"]["item"]).image_url = "https://example.com/old.jpg"
        db.session.commit()
    item = client.get("/admin/items/allitems", headers=auth).get_json()[0]
    assert item["image_url"] == "https://example.com/old.jpg"
    assert item["image_hosted"] is False  # flagged so the owner knows it may break


# ===================== import from a link =====================


class _Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        if self.path == "/ok.jpg":
            self._send(200, "image/jpeg", make_image(900, 600))
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/ok.jpg")
            self.end_headers()
        elif self.path == "/html":
            self._send(200, "text/html", b"<html>hello</html>")
        elif self.path == "/fake.jpg":
            self._send(200, "image/jpeg", b"this is not really a jpeg")
        elif self.path == "/huge":
            self._send(200, "image/jpeg", b"0" * (MAX_BYTES + 1000))
        else:
            self._send(404, "text/plain", b"nope")

    def _send(self, status, ctype, body):
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)


@pytest.fixture()
def image_server():
    server = HTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture()
def allow_private(app):
    """The test server is on 127.0.0.1, which production correctly refuses."""
    app.config["IMAGE_FETCH_ALLOW_PRIVATE"] = True


def test_pasting_a_link_stores_our_own_copy(client, auth, app, image_server, allow_private):
    item_id = app.ids["a"]["item"]
    res = client.patch(f"/admin/items/update/{item_id}", json={"image_url": f"{image_server}/ok.jpg"}, headers=auth)
    item = res.get_json()["item"]
    assert item["image_hosted"] is True and "127.0.0.1" not in item["image_url"]
    assert len(stored_files(app)) == 2
    with app.app_context():
        assert db.session.get(Item, item_id).image_url is None  # the external address is gone


def test_creating_an_item_with_a_link_also_hosts_it(client, auth, app, image_server, allow_private):
    res = client.post(
        "/admin/items/add",
        json={"name": "Thé", "price": 10, "subcategory_id": app.ids["a"]["sub"], "image_url": f"{image_server}/redirect"},
        headers=auth,
    )
    assert res.status_code == 201 and res.get_json()["item"]["image_hosted"] is True


@pytest.mark.parametrize("path", ["/html", "/fake.jpg", "/missing", "/huge"])
def test_bad_links_are_refused_and_change_nothing(client, auth, app, image_server, allow_private, path):
    item_id = app.ids["a"]["item"]
    res = client.patch(f"/admin/items/update/{item_id}", json={"image_url": image_server + path}, headers=auth)
    assert res.status_code == 400 and res.get_json()["error"]
    assert stored_files(app) == []


def test_failed_update_does_not_leave_downloaded_files_behind(client, auth, app, image_server, allow_private):
    item_id = app.ids["a"]["item"]
    res = client.patch(
        f"/admin/items/update/{item_id}",
        json={"image_url": f"{image_server}/ok.jpg", "price": -5},  # price is invalid
        headers=auth,
    )
    assert res.status_code == 400 and stored_files(app) == []


def test_clearing_the_link_removes_the_photo(client, auth, app, image_server, allow_private):
    item_id = app.ids["a"]["item"]
    client.patch(f"/admin/items/update/{item_id}", json={"image_url": f"{image_server}/ok.jpg"}, headers=auth)
    res = client.patch(f"/admin/items/update/{item_id}", json={"image_url": ""}, headers=auth)
    assert res.get_json()["item"]["image_url"] is None and stored_files(app) == []


def test_resending_the_current_photo_does_not_download_again(client, auth, app, image_server, allow_private):
    item_id = app.ids["a"]["item"]
    first = client.patch(f"/admin/items/update/{item_id}", json={"image_url": f"{image_server}/ok.jpg"}, headers=auth).get_json()["item"]
    again = client.patch(f"/admin/items/update/{item_id}", json={"image_url": first["image_url"], "price": 22}, headers=auth).get_json()["item"]
    assert again["image_url"] == first["image_url"] and len(stored_files(app)) == 2


def test_production_refuses_private_addresses_through_the_api(client, auth, app, image_server):
    # no allow_private fixture: this is how a real deployment behaves
    item_id = app.ids["a"]["item"]
    res = client.patch(f"/admin/items/update/{item_id}", json={"image_url": f"{image_server}/ok.jpg"}, headers=auth)
    assert res.status_code == 400 and stored_files(app) == []


# ===================== SSRF protection (unit level) =====================


@pytest.mark.parametrize(
    "address",
    ["127.0.0.1", "10.0.0.5", "172.16.0.1", "192.168.1.1", "169.254.169.254", "100.64.0.1", "0.0.0.0", "224.0.0.1", "::1", "fc00::1", "fe80::1", "::ffff:10.0.0.1"],
)
def test_internal_addresses_are_not_public(address):
    assert fetch._is_public(address) is False


@pytest.mark.parametrize("address", ["8.8.8.8", "1.1.1.1", "93.184.216.34", "2606:4700:4700::1111"])
def test_internet_addresses_are_public(address):
    assert fetch._is_public(address) is True


@pytest.mark.parametrize(
    "url",
    [
        "file:///etc/passwd",
        "ftp://example.com/a.jpg",
        "gopher://example.com/",
        "javascript:alert(1)",
        "data:image/png;base64,AAAA",
        "http://user:secret@example.com/a.jpg",
        "http://127.0.0.1/a.jpg",
        "http://127.0.0.1:8080/a.jpg",
        "http://localhost/a.jpg",
        "http://[::1]/a.jpg",
        "http://169.254.169.254/latest/meta-data/",
        "http://10.0.0.1/a.jpg",
        "http://2130706433/",  # 127.0.0.1 written as one number
        "http://0x7f.0.0.1/",
        "https://example.com:8443/a.jpg",
        "http:///nohost",
        "",
    ],
)
def test_dangerous_links_are_refused_before_any_request(url):
    with pytest.raises(FetchError):
        fetch_image_bytes(url)


def test_every_redirect_hop_is_checked(image_server, monkeypatch):
    """A friendly first link must not be able to bounce us to an internal address."""
    checked = []
    real_resolve = fetch._resolve

    def spy(host, port, allow_private):
        checked.append(host)
        if host == "internal.test":
            raise FetchError("This link is not allowed")
        return real_resolve(host, port, allow_private)

    monkeypatch.setattr(fetch, "_resolve", spy)

    class Redirector(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", "http://internal.test/secret")
            self.end_headers()

    server = HTTPServer(("127.0.0.1", 0), Redirector)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(FetchError):
            fetch_image_bytes(f"http://127.0.0.1:{server.server_port}/start", allow_private=True)
    finally:
        server.shutdown()
        server.server_close()
    assert checked == ["127.0.0.1", "internal.test"]  # the second hop was validated too


def test_redirect_loops_stop():
    class Loop(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(302)
            self.send_header("Location", self.path)
            self.end_headers()

    server = HTTPServer(("127.0.0.1", 0), Loop)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        with pytest.raises(FetchError, match="redirects"):
            fetch_image_bytes(f"http://127.0.0.1:{server.server_port}/a", allow_private=True)
    finally:
        server.shutdown()
        server.server_close()


# ===================== migration command =====================


def test_rehost_command_moves_external_links_onto_our_storage(app, image_server, allow_private):
    from utils.cli import rehost_images

    with app.app_context():
        good = db.session.get(Item, app.ids["a"]["item"])
        good.image_url = f"{image_server}/ok.jpg"
        broken = Item(name="Broken", price=5, subcategory_id=app.ids["a"]["sub"], image_url=f"{image_server}/missing")
        db.session.add(broken)
        db.session.commit()
        broken_id = broken.id

    result = app.test_cli_runner().invoke(rehost_images)
    assert result.exit_code == 0, result.output
    assert "1 re-hosted, 1 failed" in result.output

    with app.app_context():
        assert db.session.get(Item, app.ids["a"]["item"]).image_key
        assert db.session.get(Item, app.ids["a"]["item"]).image_url is None
        assert db.session.get(Item, broken_id).image_url.endswith("/missing")  # untouched, reported

    again = app.test_cli_runner().invoke(rehost_images)
    assert "1 re-hosted" not in again.output  # idempotent: already-hosted items are skipped


def test_rehost_dry_run_changes_nothing(app, image_server, allow_private):
    from utils.cli import rehost_images

    with app.app_context():
        db.session.get(Item, app.ids["a"]["item"]).image_url = f"{image_server}/ok.jpg"
        db.session.commit()
    result = app.test_cli_runner().invoke(rehost_images, ["--dry-run"])
    assert "would download" in result.output and stored_files(app) == []


def test_stats_flag_photos_that_still_live_on_external_links(client, auth, app):
    with app.app_context():
        db.session.get(Item, app.ids["a"]["item"]).image_url = "https://example.com/old.jpg"
        db.session.commit()
    health = client.get("/admin/stats", headers=auth).get_json()["health"]
    assert health["external_images"] == 1 and health["missing_image"] == 0

    post_file(client, auth, app.ids["a"]["item"], make_image())  # re-hosting fixes it
    health = client.get("/admin/stats", headers=auth).get_json()["health"]
    assert health["external_images"] == 0
