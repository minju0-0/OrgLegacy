from django.urls import path

from . import views

urlpatterns = [
    path("<int:org_id>/ratings/", views.RatingsOverview.as_view(), name="ratings_overview"),            # JOIN
    path("<int:org_id>/ratings/unrated/", views.UnratedSuppliers.as_view(), name="suppliers_unrated"),  # SUBQUERY
    path("<int:org_id>/suppliers/<int:pk>/rate/", views.RateSupplier.as_view(), name="rating_submit"),
]
