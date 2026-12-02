from flask_wtf import FlaskForm
from wtforms import StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, Length

from forms.auth_forms import validate_username_field


class ProfileForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired()])
    username = StringField("Username", validators=[DataRequired(), validate_username_field])
    email = StringField("Email", validators=[DataRequired(), Email()])
    bio = TextAreaField(
        "Bio",
        default="no-bio",
        validators=[Length(max=600, message="Bio  must be 600 characters or fewer.")],
    )
    submit = SubmitField("Update Profile")


class ContactForm(FlaskForm):
    name = StringField("Your Name", validators=[DataRequired()])
    email = StringField("Your Email", validators=[DataRequired(), Email()])
    phone = StringField("Phone (Optional)")
    message = TextAreaField("Your Message", validators=[DataRequired()])
    submit = SubmitField("Send Message")


class newsletterForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
