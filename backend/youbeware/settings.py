"""YouBeware settings. Everything that differs between machines comes from the environment."""

import os
from pathlib import Path

import dj_database_url
from django.core.exceptions import ImproperlyConfigured

BASE_DIR = Path(__file__).resolve().parent.parent
REPO_DIR = BASE_DIR.parent


def env_bool(name, default=False):
    return os.environ.get(name, str(default)).strip().lower() in {"1", "true", "yes", "on"}


DEBUG = env_bool("YOUBEWARE_DEBUG")
SECRET_KEY = os.environ.get("YOUBEWARE_SECRET_KEY", "")
if not SECRET_KEY:
    if not DEBUG:
        raise ImproperlyConfigured("Set YOUBEWARE_SECRET_KEY, or YOUBEWARE_DEBUG=1 on your own machine.")
    SECRET_KEY = "development-only-not-a-secret"

ALLOWED_HOSTS = [h for h in os.environ.get("YOUBEWARE_HOSTS", "localhost,127.0.0.1").split(",") if h]
CSRF_TRUSTED_ORIGINS = [o for o in os.environ.get("YOUBEWARE_ORIGINS", "").split(",") if o]

INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "rest_framework",
    "accounts",
    "payments",
    "newsroom",
]

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "youbeware.middleware.ContentSecurityPolicy",
    "whitenoise.middleware.WhiteNoiseMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

ROOT_URLCONF = "youbeware.urls"
WSGI_APPLICATION = "youbeware.wsgi.application"
TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
            ]
        },
    }
]

DATABASES = {
    "default": dj_database_url.config(
        env="DATABASE_URL", default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}", conn_max_age=60
    )
}
if DATABASES["default"]["ENGINE"].endswith("sqlite3"):
    # SQLite has no row locks. Taking the write lock when a transaction opens is
    # what stops two payments from reading the same balance.
    DATABASES["default"].setdefault("OPTIONS", {}).update({"transaction_mode": "IMMEDIATE", "timeout": 20})

AUTH_USER_MODEL = "accounts.User"
AUTH_PASSWORD_VALIDATORS = [
    {"NAME": f"django.contrib.auth.password_validation.{name}"}
    for name in (
        "UserAttributeSimilarityValidator",
        "MinimumLengthValidator",
        "CommonPasswordValidator",
        "NumericPasswordValidator",
    )
]

LANGUAGE_CODE = "en-us"
TIME_ZONE = "UTC"
USE_TZ = True
DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"

STATIC_URL = "/static/"
STATIC_ROOT = BASE_DIR / "staticfiles"
# The built Angular site. WhiteNoise serves its files; urls.py serves index.html.
FRONTEND_DIR = Path(os.environ.get("YOUBEWARE_FRONTEND", REPO_DIR / "frontend/dist/frontend/browser"))
if FRONTEND_DIR.is_dir():
    WHITENOISE_ROOT = FRONTEND_DIR

# Uploads are never served straight from disk: paid stories need an access check.
MEDIA_ROOT = Path(os.environ.get("YOUBEWARE_MEDIA", BASE_DIR / "media"))
MAX_UPLOAD_BYTES = int(os.environ.get("YOUBEWARE_MAX_UPLOAD_MB", "500")) * 1024 * 1024

SESSION_COOKIE_SECURE = CSRF_COOKIE_SECURE = not DEBUG
SESSION_COOKIE_SAMESITE = CSRF_COOKIE_SAMESITE = "Lax"
SECURE_SSL_REDIRECT = env_bool("YOUBEWARE_SSL_REDIRECT", not DEBUG)
SECURE_HSTS_SECONDS = 0 if DEBUG else 31536000
if env_bool("YOUBEWARE_BEHIND_PROXY"):
    SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")

REST_FRAMEWORK = {
    "DEFAULT_AUTHENTICATION_CLASSES": ["rest_framework.authentication.SessionAuthentication"],
    "DEFAULT_PERMISSION_CLASSES": ["rest_framework.permissions.IsAuthenticatedOrReadOnly"],
    "DEFAULT_RENDERER_CLASSES": ["rest_framework.renderers.JSONRenderer"],
    "DEFAULT_THROTTLE_RATES": {"auth": "20/min", "challenge": "20/hour", "pay": "60/min"},
    "DEFAULT_THROTTLE_CLASSES": ["rest_framework.throttling.ScopedRateThrottle"],
    "EXCEPTION_HANDLER": "youbeware.errors.handler",
}

# --- Money ----------------------------------------------------------------
# Every amount is a whole number of gold milligrams, NOMGR's unit.

# The journalist's cut of each payment, in hundredths of a percent.
JOURNALIST_CUT_BPS = int(os.environ.get("YOUBEWARE_JOURNALIST_CUT_BPS", "8500"))
if not 0 <= JOURNALIST_CUT_BPS <= 10000:
    raise ImproperlyConfigured("YOUBEWARE_JOURNALIST_CUT_BPS must be between 0 and 10000.")
SUBSCRIPTION_DAYS = 30
NOMGR_BRIDGE = os.environ.get("NOMGR_BRIDGE", str(REPO_DIR / "nomgr_bridge/nomgr_bridge"))
