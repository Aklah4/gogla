from flask import render_template
from werkzeug.exceptions import HTTPException


def register_error_handlers(app):
    @app.errorhandler(400)
    def bad_request(_error):
        return render_template("errors/400.html"), 400

    @app.errorhandler(403)
    def forbidden(_error):
        return render_template("errors/403.html"), 403

    @app.errorhandler(404)
    def not_found(_error):
        return render_template("errors/404.html"), 404

    @app.errorhandler(500)
    def internal_error(error):
        app.logger.exception("Unhandled application error: %s", error)
        return render_template("errors/500.html"), 500

    @app.errorhandler(502)
    @app.errorhandler(503)
    def service_unavailable(error):
        return render_template("errors/502.html"), error.code

    @app.errorhandler(HTTPException)
    def http_error(error):
        if error.code == 413:
            return "The uploaded file is too large.", 413
        return error
