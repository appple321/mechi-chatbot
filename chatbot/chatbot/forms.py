from django import forms
from django.contrib.auth import get_user_model
from django.contrib.auth.forms import AuthenticationForm, UserCreationForm

User = get_user_model()


class LoginForm(AuthenticationForm):
    username = forms.CharField(
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "placeholder": "Enter your username",
                "autocomplete": "username",
                "autofocus": True,
            }
        )
    )
    password = forms.CharField(
        widget=forms.PasswordInput(
            attrs={
                "class": "input",
                "placeholder": "Enter your password",
                "autocomplete": "current-password",
            }
        )
    )


class RegisterForm(UserCreationForm):
    first_name = forms.CharField(
        max_length=80,
        required=False,
        label="Full name (optional)",
        widget=forms.TextInput(attrs={"class": "input", "placeholder": "Your name"}),
    )
    email = forms.EmailField(
        required=False,
        label="Email (optional)",
        widget=forms.EmailInput(attrs={"class": "input", "placeholder": "you@example.com"}),
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "email", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update(
            {"class": "input", "placeholder": "Choose a username", "autocomplete": "username"}
        )
        self.fields["password1"].widget.attrs.update(
            {"class": "input", "placeholder": "Create a password", "autocomplete": "new-password"}
        )
        self.fields["password2"].widget.attrs.update(
            {"class": "input", "placeholder": "Confirm password", "autocomplete": "new-password"}
        )


class KnowledgeEditForm(forms.Form):
    content = forms.CharField(
        widget=forms.Textarea(
            attrs={
                "class": "textarea editor-textarea",
                "rows": 24,
                "spellcheck": "false",
                "id": "knowledge-editor",
            }
        ),
        label="Campus Knowledge File (campus_info.txt)",
    )
    note = forms.CharField(
        max_length=200,
        required=False,
        label="Revision note (optional)",
        widget=forms.TextInput(
            attrs={
                "class": "input",
                "placeholder": "Short note describing this update",
            }
        ),
    )


class AdminCreateUserForm(UserCreationForm):
    first_name = forms.CharField(
        max_length=80,
        required=False,
        label="Full name (optional)",
        widget=forms.TextInput(attrs={"class": "input", "placeholder": "Full name"}),
    )
    email = forms.EmailField(
        required=False,
        widget=forms.EmailInput(attrs={"class": "input", "placeholder": "Email address"}),
    )
    is_staff = forms.BooleanField(
        required=False,
        label="Grant admin access",
    )

    class Meta:
        model = User
        fields = ("username", "first_name", "email", "is_staff", "password1", "password2")

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["username"].widget.attrs.update({"class": "input", "placeholder": "Username"})
        self.fields["password1"].widget.attrs.update({"class": "input", "placeholder": "Password"})
        self.fields["password2"].widget.attrs.update({"class": "input", "placeholder": "Confirm password"})
