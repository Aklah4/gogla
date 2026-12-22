from flask_wtf import FlaskForm
from wtforms import SelectField, StringField, SubmitField, TextAreaField
from wtforms.validators import DataRequired, Email, Length, Optional


class InquiryForm(FlaskForm):
    name = StringField("Your name", validators=[DataRequired(), Length(max=120)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=254)])
    phone = StringField("Phone / WhatsApp", validators=[DataRequired(), Length(max=40)])
    category = SelectField(
        "How can we help?",
        choices=[
            ("general", "General inquiry"),
            ("partnership", "Partnership"),
            ("volunteer", "Volunteering"),
            ("program", "Programs"),
        ],
        validators=[DataRequired()],
    )
    message = TextAreaField("Message", validators=[DataRequired(), Length(min=10, max=5000)])
    website = StringField("Website", validators=[Optional(), Length(max=200)])
    submit = SubmitField("Send inquiry")
