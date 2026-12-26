from django.urls import path
from . import deletion, password_reset, views

urlpatterns = [
    path('login', views.FluxionLoginView.as_view(), name='login'),
    path('signup', views.signup, name='signup'),
    path('logout', views.logout_view, name='logout'),
    path('profile', views.profile, name='profile'),
    path('delete-account', deletion.delete_account, name='delete_account'),
    path('change-password', views.FluxionPasswordChangeView.as_view(), name='change_password'),
    path('forgot-password', password_reset.FluxionPasswordResetView.as_view(), name='password_reset'),
    path('forgot-password/sent', password_reset.FluxionPasswordResetDoneView.as_view(), name='password_reset_done'),
    path('reset-password/done', password_reset.FluxionPasswordResetCompleteView.as_view(), name='password_reset_complete'),
    path('reset-password/<uidb64>/<token>', password_reset.FluxionPasswordResetConfirmView.as_view(), name='password_reset_confirm'),
]