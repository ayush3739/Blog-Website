from flask_wtf import FlaskForm
from wtforms import StringField, SubmitField, PasswordField
from wtforms.validators import DataRequired, Email, ValidationError, Length, EqualTo

from utils import RESERVED_USERNAMES, is_valid_username


def validate_username_field(form, field):
    value = (field.data or "").strip().lower()
    field.data = value
    if value in RESERVED_USERNAMES:
        raise ValidationError("That username is reserved. Please choose another.")
    if not is_valid_username(value):
        raise ValidationError(
            "Username must be 3-30 characters and use only letters, numbers, '-' or '_'."
        )


class RegisterForm(FlaskForm):
    name = StringField("Name", validators=[DataRequired()])
    username = StringField("Username", validators=[DataRequired(), validate_username_field])
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired(), Length(min=8)])
    submit = SubmitField("SIGN ME UP!")


class LoginForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    password = PasswordField("Password", validators=[DataRequired()])
    submit = SubmitField("LET ME IN!")


class reset_emailForm(FlaskForm):
    email = StringField("Email", validators=[DataRequired(), Email()])
    submit = SubmitField("Send OTP")


class OTP_Form(FlaskForm):
    otp = StringField("OTP", validators=[DataRequired()])
    submit = SubmitField("Send Otp")


class Password_Form(FlaskForm):
    new_pass = PasswordField("New Password", validators=[DataRequired(), Length(min=8)])
    confirm_pass = PasswordField(
        "Confirm_Password",
        validators=[DataRequired(), EqualTo("new_pass", message="Passwords must match.")],
    )
    submit = SubmitField("Change Password!")
