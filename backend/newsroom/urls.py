from django.urls import path

from . import views

urlpatterns = [
    path("stories", views.Feed.as_view()),
    path("stories/<slug:slug>", views.StoryPage.as_view()),
    path("stories/<slug:slug>/versions", views.Versions.as_view()),
    path("stories/<slug:slug>/challenges", views.Challenges.as_view()),
    path("challenges/<int:pk>/answer", views.Answer.as_view()),
    path("media/<int:pk>", views.MediaFile.as_view()),
    path("journalists/<slug:slug>", views.JournalistPage.as_view()),
    path("newsroom", views.Newsroom.as_view()),
    path("newsroom/application", views.Application.as_view()),
    path("newsroom/profile", views.Profile.as_view()),
    path("newsroom/stories", views.Drafts.as_view()),
    path("newsroom/stories/<slug:slug>", views.Draft.as_view()),
    path("newsroom/stories/<slug:slug>/publish", views.Publish.as_view()),
    path("newsroom/stories/<slug:slug>/versions", views.Revise.as_view()),
    path("newsroom/stories/<slug:slug>/price", views.Price.as_view()),
    path("newsroom/stories/<slug:slug>/media", views.Upload.as_view()),
    path("newsroom/media/<int:pk>", views.MediaFile.as_view()),
]
