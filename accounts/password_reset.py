"""Forgot password: request page, check-your-email page, set-new-password page, done page.
Django does the hard parts (token, link check, password rules). This file adds the Fluxion look and two limits:
  - 5 requests per hour from one IP address
  - 3 reset mails per hour to one email address
The limits use the default cache."""
import hashlib

from django.conf import settings
from django.contrib import messages
from django.contrib.auth.forms import PasswordResetForm, SetPasswordForm
from django.contrib.auth.views import (
    PasswordResetCompleteView, PasswordResetConfirmView, PasswordResetDoneView, PasswordResetView,
)
from django.core.cache import cache
from django.http import HttpResponseRedirect
from django.urls import reverse_lazy

from core.limits import client_ip

from .forms import StyledFormMixin

IP_LIMIT = 5
EMAIL_LIMIT = 3
WINDOW = 3600   # one hour, in seconds


def _count(key):
    """Add 1 to a counter that lives for one hour. Returns the new count."""
    cache.add(key, 0, WINDOW)
    try:
        return cache.incr(key)
    except ValueError:   # the counter expired between add and incr
        cache.set(key, 1, WINDOW)
        return 1


class ResetRequestForm(StyledFormMixin, PasswordResetForm):
    labels = {'email': 'Email'}
    placeholders = {'email': 'you@example.com'}


class ResetConfirmForm(StyledFormMixin, SetPasswordForm):
    labels = {'new_password1': 'New password', 'new_password2': 'Confirm new password'}


class FluxionPasswordResetView(PasswordResetView):
    template_name = 'auth/password_reset.html'
    form_class = ResetRequestForm
    email_template_name = 'auth/email/password_reset_email.txt'
    subject_template_name = 'auth/email/password_reset_subject.txt'
    success_url = reverse_lazy('password_reset_done')

    def post(self, request, *args, **kwargs):
        if _count('pwreset-ip:' + client_ip(request)) > IP_LIMIT:
            messages.error(request, 'Too many requests. Try again in an hour.')
            return self.render_to_response(self.get_context_data(form=self.form_class()), status=429)
        return super().post(request, *args, **kwargs)

    def form_valid(self, form):
        email = form.cleaned_data['email'].strip().lower()
        if _count('pwreset-mail:' + hashlib.sha256(email.encode()).hexdigest()) > EMAIL_LIMIT:
            # no mail, but the same page as a sent mail: nobody learns anything from the limit
            return HttpResponseRedirect(self.get_success_url())
        self.extra_email_context = {'valid_hours': max(1, settings.PASSWORD_RESET_TIMEOUT // 3600)}
        return super().form_valid(form)


class FluxionPasswordResetDoneView(PasswordResetDoneView):
    template_name = 'auth/password_reset_done.html'


class FluxionPasswordResetConfirmView(PasswordResetConfirmView):
    template_name = 'auth/password_reset_confirm.html'
    form_class = ResetConfirmForm
    success_url = reverse_lazy('password_reset_complete')


class FluxionPasswordResetCompleteView(PasswordResetCompleteView):
    template_name = 'auth/password_reset_complete.html'
