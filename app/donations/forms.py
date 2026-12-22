from flask_wtf import FlaskForm
from wtforms import DecimalField, StringField, SubmitField
from wtforms.validators import DataRequired, Email, Length, NumberRange


class DonationForm(FlaskForm):
    name = StringField("Your name", validators=[DataRequired(), Length(max=120)])
    email = StringField("Email", validators=[DataRequired(), Email(), Length(max=254)])
    phone = StringField("Phone / WhatsApp", validators=[DataRequired(), Length(max=40)])
    amount = DecimalField(
        "Donation amount", validators=[DataRequired(), NumberRange(min=0.01)]
    )
    submit = SubmitField("Continue to secure payment")
