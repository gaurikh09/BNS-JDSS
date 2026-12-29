from django.contrib.auth.views import LogoutView
from django.urls import path

from . import views

app_name = "hindi_review"

urlpatterns = [
    path("", views.queue, name="queue"),
    path("login/", views.ReviewLoginView.as_view(), name="login"),
    path("logout/", LogoutView.as_view(next_page="hindi_review:login"), name="logout"),
    path("export.csv", views.export, name="export"),
    path("rebuild-index/", views.rebuild_index, name="rebuild_index"),
    path("<int:pk>/", views.review, name="review"),
    path("<int:pk>/page/<int:page_no>.png", views.page_image, name="page_image"),
    path("<int:pk>/hints/", views.hints, name="hints"),
]
