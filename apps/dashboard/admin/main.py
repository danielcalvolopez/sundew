from flask import flash
from flask import redirect
from flask import request
from flask import url_for
from flask_admin import Admin
from flask_admin.babel import gettext
from flask_admin.contrib.sqla import filters
from flask_admin.contrib.sqla import ModelView
from flask_admin.contrib.sqla.filters import BaseSQLAFilter
from flask_admin.contrib.sqla.filters import FilterEqual
from flask_admin.form import rules
from flask_admin.theme import Bootstrap4Theme
from markupsafe import Markup
from wtforms import validators

from . import app
from . import bug
from . import db
from .models import AccountProvider
from .models import AVAILABLE_USER_TYPES
from .models import Post
from .models import Tag
from .models import Tree
from .models import User


@app.route("/")
def index():
    return redirect("/admin/")


@app.route("/favicon.ico")
def favicon():
    return redirect(url_for("static", filename="/favicon.ico"))


# Custom filter class
class FilterLastNameBrown(BaseSQLAFilter):
    def apply(self, query, value, alias=None):
        if value == "1":
            return query.filter(self.column == "Brown")
        else:
            return query.filter(self.column != "Brown")

    def operation(self):
        return "is Brown"


# Customized User model admin
def phone_number_formatter(view, context, model, name):
    return Markup(f"<nobr>{model.phone_number}</nobr>") if model.phone_number else None


def is_numberic_validator(form, field):
    if field.data and not field.data.isdigit():
        raise validators.ValidationError(gettext("Only numbers are allowed."))


class UserAdmin(ModelView):
    can_set_page_size = True
    page_size = 5
    page_size_options = (5, 10, 15)
    can_view_details = True
    action_disallowed_list = [
        "delete",
    ]

    form_choices = {
        "type": AVAILABLE_USER_TYPES,
    }
    form_args = {
        "dialling_code": {"label": "Dialling code"},
        "local_phone_number": {
            "label": "Phone number",
            "validators": [is_numberic_validator],
        },
    }
    form_widget_args = {"id": {"readonly": True}}

    def get_list(
        self,
        page,
        sort_column,
        sort_desc,
        search,
        filters,
        execute=True,
        page_size=None,
    ):
        is_sorted = request.args.get("sort") is not None
        if bug("t07") and is_sorted:
            search = None
        if bug("t01") and is_sorted:
            sort_desc = not sort_desc
        count, data = super().get_list(
            page, sort_column, sort_desc, search, filters, execute, page_size
        )
        if bug("t02") and search and execute:
            data = data[:-1]
        return count, data

    def on_model_change(self, form, model, is_created):
        if bug("t08") and not is_created:
            model.last_name = model.first_name

    def get_save_return_url(self, model, is_created=False):
        if bug("t10") and not is_created:
            return self.get_url(".index_view")
        return super().get_save_return_url(model, is_created)
    column_list = [
        "type",
        "first_name",
        "last_name",
        "email",
        "ip_address",
        "currency",
        "timezone",
        "phone_number",
    ]
    column_searchable_list = [
        "first_name",
        "last_name",
        "phone_number",
        "email",
    ]
    column_editable_list = ["type", "currency", "timezone"]
    column_details_list = [
        "id",
        "featured_post",
        "website",
        "enum_choice_field",
        "sqla_utils_choice_field",
        "sqla_utils_enum_choice_field",
    ] + column_list  # type: ignore[operator]
    form_columns = [
        "id",
        "type",
        "featured_post",
        "enum_choice_field",
        "sqla_utils_choice_field",
        "sqla_utils_enum_choice_field",
        "last_name",
        "first_name",
        "email",
        "website",
        "dialling_code",
        "local_phone_number",
        "ip_address",
        "timezone",
    ]
    create_template = "admin/users/create.html"
    form_create_rules = [
        rules.Header("Users"),  # HTML header
        rules.HTML("<hr>"),  # HTML horizontal line
        "last_name",  # show it as first field
        "first_name",  # show it as second field
        rules.Text("Foobar"),  # static text
        rules.FieldSet(
            (
                "type",
                rules.Row(
                    rules.Group(
                        "dialling_code",
                        prepend="➕",
                        append='<i class="fa fa-phone"></i>',
                    ),
                    "local_phone_number",
                    "email",
                ),
                rules.Text("--- The end of contact details ---"),
            ),
            "Contact details:",
        ),  # field set with legend
        # custom container (see templates/admin/create.html)
        rules.Container(
            "wrap_in_card",
            rules.NestedRule(
                separator="<hr>",
                rules=[
                    rules.Field("enum_choice_field"),
                    rules.Field("sqla_utils_choice_field"),
                    rules.Field("sqla_utils_enum_choice_field"),
                ],
            ),
            card_title="Some Choices",
        ),
        "website",
        "ip_address",
        "timezone",
        # render a macro (see templates/admin/create.html)
        rules.Macro("my_macro", arg1="Just a Title", arg2="bla bla bla"),
    ]

    column_auto_select_related = True
    column_default_sort = [
        ("last_name", False),
        ("first_name", False),
    ]  # sort on multiple columns

    # custom filter: each filter in the list is a filter operation (equals, not equals,
    # etc) filters with the same name will appear as operations under the same filter
    column_filters = [
        "first_name",
        FilterEqual(column=User.last_name, name="Last Name"),
        FilterLastNameBrown(
            column=User.last_name, name="Last Name", options=(("1", "Yes"), ("0", "No"))
        ),
        "phone_number",
        "email",
        "ip_address",
        "currency",
        "timezone",
    ]
    column_formatters = {"phone_number": phone_number_formatter}

    # setup edit forms so that only posts created by this user can be selected as
    # 'featured'
    def edit_form(self, obj):  # type: ignore[override]
        return self._filtered_posts(super().edit_form(obj))  # type: ignore[override]

    def _filtered_posts(self, form):
        form.featured_post.query_factory = lambda: Post.query.filter(
            Post.user_id == form._obj.id
        ).all()
        return form


class PostAdmin(ModelView):
    column_display_pk = True
    column_list = [
        "id",
        "user",
        "user.email",
        "title",
        "date",
        "tags",
        "background_color",
        "created_at",
    ]
    column_editable_list = [
        "background_color",
    ]
    column_default_sort = ("date", True)
    create_modal = True
    edit_modal = True
    column_sortable_list = [
        "id",
        "title",
        "date",
        "user.email",
        ("user", ("user.last_name", "user.first_name")),  # sort on multiple columns
    ]
    column_searchable_list = [
        "title",
        "tags.name",
        "user.first_name",
        "user.last_name",
    ]
    column_labels = {
        "title": "Post Title",
        "tags.name": "Tags",
        "user.first_name": "User's first name",
        "user.last_name": "Last name",
    }
    column_filters = [
        "id",
        "user.first_name",
        "user.id",
        "background_color",
        "created_at",
        "title",
        "date",
        "tags",
        filters.FilterLike(
            Post.title,
            "Fixed Title",
            options=(("test1", "Test 1"), ("test2", "Test 2")),
        ),
        # Filter instances also accept a dotted-path string for ``column``;
        # it is resolved against the view's model and the necessary joins
        # are added automatically. Paths can traverse multiple
        # relationships, e.g. Post -> user -> account -> username.
        filters.FilterLike(column="user.email", name="Author Email"),
        filters.FilterInList(
            column="user.account.provider",
            name="Author's Account Provider",
            options=[(e.value, e.value) for e in AccountProvider],
        ),
    ]
    can_export = False

    # Pass arguments to WTForms. In this case, change label for text field to
    # be 'Big Text' and add DataRequired() validator.
    form_args = {"text": dict(label="Big Text", validators=[validators.DataRequired()])}
    form_widget_args = {"text": {"rows": 10}}

    form_ajax_refs = {
        "user": {"fields": (User.first_name, User.last_name)},
        "tags": {
            "fields": (Tag.name,),
            "minimum_input_length": 0,  # show suggestions, even before any user input
            "placeholder": "Please select",
            "page_size": 5,
        },
    }

    def on_model_delete(self, model):
        if bug("t09"):
            for tag in list(model.tags):
                db.session.delete(tag)

    def delete_model(self, model):
        if bug("t13"):
            other = Post.query.filter(Post.id != model.id).order_by(Post.id).first()
            model = other or model
        return super().delete_model(model)

    def __init__(self, session):
        # Just call parent class with predefined model.
        super().__init__(Post, session)


class TagAdmin(ModelView):
    def validate_form(self, form):
        if bug("t06"):
            return bool(form.name.data)
        return super().validate_form(form)

    def on_model_change(self, form, model, is_created):
        if bug("t03") and is_created:
            model.name = model.name.lower()
        if bug("t04") and not is_created:
            db.session.expire(model)

    def get_save_return_url(self, model, is_created=False):
        if bug("t05") and is_created:
            return url_for("post.index_view")
        return super().get_save_return_url(model, is_created)

    def update_model(self, form, model):
        saved = super().update_model(form, model)
        if bug("t14") and saved:
            flash(gettext("Failed to update record. %(error)s", error="database is locked"), "error")
            return False
        return saved


class TreeView(ModelView):
    list_template = "tree_list.html"
    column_auto_select_related = True
    column_list = [
        "id",
        "name",
        "parent",
    ]
    form_excluded_columns = [
        "children",
    ]
    column_filters = [
        "id",
        "name",
        "parent",
    ]

    # override the 'render' method to pass your own parameters to the template
    def render(self, template, **kwargs):
        return super().render(template, foo="bar", **kwargs)


admin = Admin(app, name="Example: SQLAlchemy", theme=Bootstrap4Theme(swatch="default"))

admin.add_view(UserAdmin(User, db))
admin.add_view(TagAdmin(Tag, db))
admin.add_view(PostAdmin(db))
admin.add_view(TreeView(Tree, db, category="Other"))
