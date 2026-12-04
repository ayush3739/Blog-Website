from flask_wtf import FlaskForm
from wtforms import StringField, SubmitField, HiddenField, SelectField, TextAreaField
from wtforms.validators import DataRequired, Length

COMMUNITY_FLAIRS = [
    ("Discussion", "Discussion"),
    ("Question", "Question"),
    ("Showcase", "Showcase"),
    ("Help", "Help"),
    ("Resource", "Resource"),
]


class CommunityPostForm(FlaskForm):
    title = StringField("Title", validators=[DataRequired(), Length(min=3, max=180)])
    flair = SelectField("Flair", choices=COMMUNITY_FLAIRS, validators=[DataRequired()])
    body = TextAreaField("Body", validators=[DataRequired(), Length(min=10, max=2000)])
    submit = SubmitField("Post to Community")


class CommunityCommentForm(FlaskForm):
    parent_id = HiddenField()
    comment = TextAreaField(
        "Reply",
        validators=[DataRequired(), Length(min=1, max=500, message="Reply must be 500 characters or fewer.")],
    )
    submit = SubmitField("Post Reply")
