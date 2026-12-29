"""retrieval URL configuration."""

from django.urls import path
from .views import RetrievalSearchView, RetrievalStatusView

urlpatterns = [
    path("search/",  RetrievalSearchView.as_view(),  name="retrieval-search"),
    path("status/",  RetrievalStatusView.as_view(),  name="retrieval-status"),
]
