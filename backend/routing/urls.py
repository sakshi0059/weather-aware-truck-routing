from django.urls import path

from . import views

urlpatterns = [
    path("health/", views.health, name="health"),
    path("routes/", views.routes, name="routes"),
    path("analyze/", views.analyze, name="analyze"),
]
