from flask import Blueprint, abort, current_app, send_from_directory

media_routes = Blueprint("media_routes", __name__)

# Stored names contain a random id and are never overwritten, so they can be cached
# "forever": a replaced photo gets a new name, hence a new URL.
ONE_YEAR = 365 * 24 * 3600


@media_routes.get("/<path:key>")
def serve_media(key):
    """Serve uploaded photos from the local upload folder.

    In production, point MEDIA_BASE_URL at a CDN / object storage instead and this
    route simply is not used. send_from_directory refuses any path outside the folder.
    """
    if not key.endswith(".webp"):
        abort(404)
    # Stated explicitly: guessing from the file name depends on the OS (Windows often
    # lacks .webp), and with "nosniff" below a wrong type would stop browsers showing it.
    response = send_from_directory(
        current_app.config["UPLOAD_DIR"],
        key,
        mimetype="image/webp",
        max_age=ONE_YEAR,
        conditional=True,
    )
    response.headers["Cache-Control"] = f"public, max-age={ONE_YEAR}, immutable"
    response.headers["X-Content-Type-Options"] = "nosniff"
    return response
