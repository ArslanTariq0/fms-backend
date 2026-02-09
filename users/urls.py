from django.urls import path

from users.apis.views import MeView,ChangePasswordView

urlpatterns = [
    path("me/", MeView.as_view(), name="me"),
    path("change-password/",ChangePasswordView.as_view(),name="change-password")
]
