from flask_wtf import FlaskForm
from wtforms import StringField, SubmitField, HiddenField, SelectMultipleField, SelectField, TextAreaField, IntegerField
from wtforms.validators import DataRequired, URL, ValidationError, Length, Optional
from wtforms.widgets import ListWidget, CheckboxInput
from flask_ckeditor import CKEditorField


def category_Selected(form, field):
    if not field.data or field.data == 0:
        raise ValidationError("Please select a category.")


class CreatePostForm(FlaskForm):
    title = StringField("Blog Post Title", validators=[DataRequired()])
    subtitle = StringField("Subtitle", validators=[DataRequired()])
    img_url = StringField("Blog Image URL", validators=[DataRequired(), URL()])
    body = CKEditorField("Blog Content", validators=[DataRequired()])
    category = SelectField("Category", coerce=int, validators=[category_Selected], validate_choice=False)
    tags = SelectMultipleField(
        "Tags",
        coerce=int,
        widget=ListWidget(prefix_label=False),
        option_widget=CheckboxInput(),
    )
    series_id = SelectField("Series (Optional)", coerce=int, validate_choice=False)
    new_series_title = StringField("Or Create New Series", validators=[Optional(), Length(max=200)])
    series_order = IntegerField("Part Number", validators=[Optional()])
    submit = SubmitField("Submit Post")


class CommentForm(FlaskForm):
    parent_id = HiddenField()
    comment = TextAreaField(
        "Comments",
        validators=[DataRequired(), Length(max=300, message="Comment must be 300 characters or fewer.")],
    )
    submit = SubmitField("Submit Comments")
