import os

from flask import Flask
from flask import request
from flask import session
from flask_babel import Babel
from flask_sqlalchemy import SQLAlchemy

app = Flask(__name__)
app.config["SECRET_KEY"] = "secret"
app.config["DATABASE_FILE"] = "db.sqlite"
app.config["SQLALCHEMY_DATABASE_URI"] = "sqlite:///" + app.config["DATABASE_FILE"]
app.config["SQLALCHEMY_ECHO"] = False
app.config["SQLALCHEMY_TRACK_MODIFICATIONS"] = False
db = SQLAlchemy(app)


def bug(flag):
    return os.environ.get("QA_BUG", "") == flag


if bug("t06"):
    app.config["FLASK_ADMIN_RAISE_ON_INTEGRITY_ERROR"] = True

MOBILE_CSS = {
    "t11": ("/admin/tag", ".list-buttons-column a.icon,.list-buttons-column .icon{position:relative;left:-1000px}"),
    "t12": ("/admin/user/edit", "input[type=submit][value=Save]{position:relative;left:120vw}"),
}


@app.after_request
def add_layout_css(response):
    for flag, (prefix, css) in MOBILE_CSS.items():
        if bug(flag) and request.path.startswith(prefix) and response.mimetype == "text/html":
            style = f"<style>@media (max-width:576px){{{css}}}</style></head>"
            response.set_data(response.get_data(as_text=True).replace("</head>", style, 1))
    return response


def get_locale():
    override = request.args.get("lang")

    if override:
        session["lang"] = override

    return session.get("lang", "en")


babel = Babel(app, locale_selector=get_locale)


import admin.main  # noqa: F401, E402
