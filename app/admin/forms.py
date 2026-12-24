from flask_wtf import FlaskForm
from wtforms import (
    BooleanField,
    FileField,
    IntegerField,
    PasswordField,
    SelectField,
    StringField,
    SubmitField,
    TextAreaField,
)
from urllib.parse import urlsplit

from wtforms.validators import (
    DataRequired,
    Email,
    EqualTo,
    Length,
    NumberRange,
    Optional,
    ValidationError,
)


def https_url(_form, field):
    value = (field.data or "").strip()
    if value:
        parsed = urlsplit(value)
        if parsed.scheme != "https" or not parsed.netloc:
            raise ValidationError("Enter a complete HTTPS URL.")


class ContentForm(FlaskForm):
    title = StringField("Title", validators=[DataRequired(), Length(max=180)])
    slug = StringField("URL slug", validators=[Optional(), Length(max=180)])
    summary = TextAreaField("Summary", validators=[Optional(), Length(max=1000)])
    body = TextAreaField("Body", validators=[Optional(), Length(max=30000)])
    status = SelectField(
        "Publishing status",
        choices=[("draft", "Draft"), ("published", "Published")],
        validators=[DataRequired()],
    )
    type = StringField("Resource type", validators=[Optional(), Length(max=40)])
    audience = StringField("Audience", validators=[Optional(), Length(max=120)])
    secure_url = StringField(
        "Media or resource URL",
        validators=[Optional(), Length(max=2000), https_url],
    )
    image_file = FileField("Featured image", validators=[Optional()])
    image_alt_text = StringField(
        "Image description", validators=[Optional(), Length(max=300)]
    )
    alt_text = StringField("Image description", validators=[Optional(), Length(max=300)])
    hero_enabled = BooleanField("Include in home hero")
    caption = StringField("Caption", validators=[Optional(), Length(max=500)])
    sort_order = IntegerField(
        "Display order", validators=[Optional(), NumberRange(min=0, max=100000)]
    )
    submit = SubmitField("Save")


class UploadForm(FlaskForm):
    file = FileField("File", validators=[DataRequired()])
    title = StringField("Title", validators=[DataRequired(), Length(max=180)])
    alt_text = StringField("Description", validators=[Optional(), Length(max=300)])
    hero_enabled = BooleanField("Include in home hero")
    submit = SubmitField("Upload")


class AboutImageForm(FlaskForm):
    file = FileField("Image file", validators=[DataRequired()])
    alt_text = StringField(
        "Alt text", validators=[DataRequired(), Length(max=300)]
    )
    submit = SubmitField("Save About Us image")


class SettingsForm(FlaskForm):
    currency = SelectField(
        "Donation currency",
        choices=[(code, code) for code in ("NGN", "USD", "GBP", "EUR", "CAD", "AUD")],
        validators=[DataRequired()],
    )
    minimum_minor = IntegerField(
        "Minimum donation (minor units)",
        validators=[DataRequired(), NumberRange(min=1, max=1000000000)],
    )
    contact_email = StringField(
        "Public contact email", validators=[Optional(), Email(), Length(max=254)]
    )
    whatsapp_number = StringField(
        "WhatsApp number", validators=[Optional(), Length(max=40)]
    )
    instagram_url = StringField(
        "Instagram URL", validators=[Optional(), Length(max=500), https_url]
    )
    facebook_url = StringField(
        "Facebook URL", validators=[Optional(), Length(max=500), https_url]
    )
    tiktok_url = StringField(
        "TikTok URL", validators=[Optional(), Length(max=500), https_url]
    )
    youtube_url = StringField(
        "YouTube URL", validators=[Optional(), Length(max=500), https_url]
    )
    submit = SubmitField("Save settings")


class AboutTextForm(FlaskForm):
    home_story = TextAreaField("Our Story", validators=[DataRequired(), Length(max=1000)])
    home_reach = TextAreaField("Our Reach", validators=[DataRequired(), Length(max=1000)])
    home_approach = TextAreaField("Our Approach", validators=[DataRequired(), Length(max=1000)])
    about_story = TextAreaField("Our Story", validators=[DataRequired(), Length(max=1000)])
    about_reach = TextAreaField("Our Reach", validators=[DataRequired(), Length(max=1000)])
    about_approach = TextAreaField("Our Approach", validators=[DataRequired(), Length(max=1000)])
    submit = SubmitField("Save section text")


class ChangePasswordForm(FlaskForm):
    current_password = PasswordField("Current password", validators=[DataRequired()])
    new_password = PasswordField(
        "New password", validators=[DataRequired(), Length(min=12, max=128)]
    )
    confirm_password = PasswordField(
        "Confirm new password",
        validators=[DataRequired(), EqualTo("new_password", message="Passwords must match.")],
    )
    submit = SubmitField("Change password")
