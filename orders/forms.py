from django import forms
from .models import Order


class CheckoutForm(forms.ModelForm):
    class Meta:
        model = Order
        fields = ["full_name", "phone_number", "address_line", "city"]
        widgets = {
            "full_name": forms.TextInput(attrs={"placeholder": "Full name"}),
            "phone_number": forms.TextInput(attrs={"placeholder": "03XXXXXXXXX"}),
            "address_line": forms.TextInput(attrs={"placeholder": "House #, Street, Area"}),
            "city": forms.TextInput(attrs={"placeholder": "City"}),
        }
