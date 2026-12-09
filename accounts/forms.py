from django import forms
from django.contrib.auth.forms import UserCreationForm
from django.contrib.auth.models import User
from .models import Profile


class RegisterForm(UserCreationForm):
    email = forms.EmailField(required=True)
    first_name = forms.CharField(max_length=100, required=True)

    class Meta:
        model = User
        fields = ["username", "first_name", "email", "password1", "password2"]

    def save(self, commit=True):
        user = super().save(commit=False)
        user.email = self.cleaned_data["email"]
        user.first_name = self.cleaned_data["first_name"]
        if commit:
            user.save()
        return user


class ProfileForm(forms.ModelForm):
    class Meta:
        model = Profile
        fields = ["phone_number", "address_line", "city"]
        widgets = {
            "phone_number": forms.TextInput(attrs={"placeholder": "03XXXXXXXXX"}),
            "address_line": forms.TextInput(attrs={"placeholder": "House #, Street, Area"}),
            "city": forms.TextInput(attrs={"placeholder": "City"}),
        }
