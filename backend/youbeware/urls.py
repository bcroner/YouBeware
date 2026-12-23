from django.conf import settings
from django.contrib import admin
from django.http import FileResponse, HttpResponse, JsonResponse
from django.urls import include, path, re_path
from django.views.decorators.csrf import ensure_csrf_cookie


@ensure_csrf_cookie
def site(request):
    """Every page address belongs to Angular's router, so they all get index.html."""
    index = settings.FRONTEND_DIR / "index.html"
    if not index.is_file():
        return HttpResponse("The site has not been built yet. Run `make frontend`.", status=503)
    response = FileResponse(index.open("rb"), content_type="text/html; charset=utf-8")
    response["Cache-Control"] = "no-cache"
    return response


urlpatterns = [
    path("admin/", admin.site.urls),
    path("api/auth/", include("accounts.urls")),
    path("api/payments/", include("payments.urls")),
    path("api/", include("newsroom.urls")),
    re_path(r"^api/.*$", lambda request: JsonResponse({"detail": "No such address."}, status=404)),
    re_path(r"^(?!static/).*$", site),
]
