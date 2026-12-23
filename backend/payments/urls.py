from django.urls import path

from . import views

urlpatterns = [
    path("wallet", views.Wallet.as_view()),
    path("stories/<slug:slug>/buy", views.BuyStory.as_view()),
    path("journalists/<slug:slug>/subscribe", views.Subscribe.as_view()),
    path("journalists/<slug:slug>/tip", views.Tip.as_view()),
    path("offers/<int:nomgr_id>", views.Receipt.as_view()),
    path("withdrawals", views.Withdrawals.as_view()),
    path("withdrawals/<int:pk>/cancel", views.CancelWithdrawal.as_view()),
    path("blocks/<str:username>", views.Block.as_view()),
]
