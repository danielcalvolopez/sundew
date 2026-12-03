from admin import app
from admin.data import build_sample_db
from jinja2 import StrictUndefined

if __name__ == "__main__":
    with app.app_context():
        build_sample_db()

    app.jinja_env.undefined = StrictUndefined
    app.run(host="0.0.0.0", port=8080)
