from django.urls import path

from . import api_views

app_name = "forum_api"

urlpatterns = [
    path("posts/", api_views.post_list, name="post-list"),
    path("posts/<int:pk>/", api_views.post_detail, name="post-detail"),
]