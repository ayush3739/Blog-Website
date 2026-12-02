from forms.auth_forms import RegisterForm, LoginForm, reset_emailForm, OTP_Form, Password_Form
from forms.post_forms import CreatePostForm, CommentForm, category_Selected
from forms.user_forms import ProfileForm, ContactForm, newsletterForm

__all__ = [
    "CreatePostForm",
    "RegisterForm",
    "LoginForm",
    "CommentForm",
    "ProfileForm",
    "ContactForm",
    "newsletterForm",
    "reset_emailForm",
    "OTP_Form",
    "Password_Form",
    "category_Selected",
]
