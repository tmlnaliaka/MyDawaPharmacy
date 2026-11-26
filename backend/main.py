from flask import Flask, send_from_directory, abort
import os

BASE = os.path.abspath(os.path.join(os.path.dirname(__file__), "..", "frontend"))
PAGES = os.path.join(BASE, "pages")
JS = os.path.join(BASE, "js")
CSS = os.path.join(BASE, "css")
COMPONENTS = os.path.join(BASE, "components")

app = Flask(__name__)


@app.route("/")
def serve_index():
    return send_from_directory(PAGES, "index.html")


@app.route("/pages/<path:filename>")
def serve_pages(filename):
    if ".." in filename:
        abort(404)
    return send_from_directory(PAGES, filename)


@app.route("/js/<path:filename>")
def serve_js(filename):
    if ".." in filename:
        abort(404)
    return send_from_directory(JS, filename)


@app.route("/css/<path:filename>")
def serve_css(filename):
    if ".." in filename:
        abort(404)
    return send_from_directory(CSS, filename)


@app.route("/components/<path:filename>")
def serve_components(filename):
    if ".." in filename:
        abort(404)
    return send_from_directory(COMPONENTS, filename)


@app.route("/<path:filename>")
def serve_page(filename):
    if ".." in filename:
        abort(404)
    if filename.endswith(".html"):
        page_path = os.path.join(PAGES, filename)
        if os.path.isfile(page_path):
            return send_from_directory(PAGES, filename)
    abort(404)


@app.errorhandler(404)
def not_found(_e):
    return "File not found in frontend directory", 404


if __name__ == "__main__":
    app.run(debug=True, port=5000)
