"""witnesses URL configuration."""

from django.urls import path
from .views import (
    DetectInconsistenciesView,
    InconsistencyListView,
    ResolveInconsistencyView,
    StatementDetailView,
    StatementListCreateView,
    WitnessDetailView,
    WitnessListCreateView,
)

urlpatterns = [
    # Witness CRUD
    path("",                                        WitnessListCreateView.as_view(),       name="witness-list-create"),
    path("<uuid:pk>/",                              WitnessDetailView.as_view(),            name="witness-detail"),
    # Statements
    path("<uuid:witness_id>/statements/",           StatementListCreateView.as_view(),     name="statement-list-create"),
    path("<uuid:witness_id>/statements/<uuid:pk>/", StatementDetailView.as_view(),         name="statement-detail"),
    # Inconsistency detection
    path("<uuid:witness_id>/detect-inconsistencies/", DetectInconsistenciesView.as_view(),  name="witness-detect-inconsistencies"),
    path("<uuid:witness_id>/inconsistencies/",      InconsistencyListView.as_view(),       name="witness-inconsistencies"),
    # Resolution (no witness_id needed — resolved by inconsistency UUID)
    path("inconsistencies/<uuid:pk>/resolve/",      ResolveInconsistencyView.as_view(),   name="inconsistency-resolve"),
]
