from django import forms

from .models import *

#登录
class Login(forms.Form):
    username = forms.CharField(
        label="昵称",
        max_length=50,
        widget=forms.TextInput(attrs={"class": "form-control required", 'placeholder': '昵称'}),

    )
    password = forms.CharField(
        label="密码",
        widget=forms.PasswordInput(attrs={"class": "form-control required", 'placeholder': '密码'}),
    )

#编辑
class Edit(forms.ModelForm):
    # 允许不改密码也能保存资料/头像
    password = forms.CharField(
        label="密码",
        required=False,
        widget=forms.PasswordInput(attrs={"class": "form-control", "placeholder": "不修改可留空"}),
    )

    class Meta:
        model = User
        fields = ["password", "username", "email", "avatar"]
        labels = {
            "password": "密码",
            "username": "昵称",
            "email": "邮箱",
            "avatar": "头像",
        }
        widgets = {
            "username": forms.TextInput(attrs={"class": "form-control"}),
            "email": forms.EmailInput(attrs={"class": "form-control"}),
            "avatar": forms.FileInput(attrs={"class": "form-control", "accept": "image/*"}),
        }

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        # 头像不强制
        if "avatar" in self.fields:
            self.fields["avatar"].required = False

#注册
class RegisterForm(forms.Form):
    username = forms.CharField(
        label="昵称(不可重复)",
        max_length=50,
        widget=forms.TextInput(attrs={"class": "form-control", 'placeholder': '昵称(不可重复)'}),
    )
    password1 = forms.CharField(
        label="密码",
        max_length=128,
        widget=forms.PasswordInput(attrs={"class": "form-control", 'placeholder': '密码'}),
    )
    password2 = forms.CharField(
        label="确认密码",
        widget=forms.PasswordInput(attrs={"class": "form-control", 'placeholder': '确认密码'}),
    )
   #以下为信息验证
    def clean_username(self):
        username = (self.cleaned_data.get("username") or "").strip()

        if not username:
            raise forms.ValidationError("用户名不能为空。")
        elif len(username) > 50:
            raise forms.ValidationError("用户名太长。")
        else:
            filter_result = User.objects.filter(username=username)
            if len(filter_result) > 0:
                raise forms.ValidationError("用户名已存在。")
        return username

    def clean_name(self):
        name = self.cleaned_data.get("name")
        filter_result = User.objects.filter(name=name)
        if len(filter_result) > 0:
            raise forms.ValidationError("Your name already exists.")
        return name

    # def clean_password1(self):
    #     password1 = self.cleaned_data.get("password1")
    #     if len(password1) < 6:
    #         raise forms.ValidationError(".")
    #     elif len(password1) > 20:
    #         raise forms.ValidationError("Your password is too long.")
    #     return password1

    def clean_password1(self):
        password1 = self.cleaned_data.get("password1")
        if len(password1) > 20:
            raise forms.ValidationError("密码不能超过20位。")
        return password1

    def clean_password2(self):
        password1 = self.cleaned_data.get("password1")
        password2 = self.cleaned_data.get("password2")

        if password1 and password2 and password1 != password2:
            raise forms.ValidationError("Password mismatch. Please enter again.")
        return password2
