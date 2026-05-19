"""
Django settings for ettefoods project.
"""

import os
import sys
from pathlib import Path

import dj_database_url
import environ
from django.core.exceptions import ImproperlyConfigured


BASE_DIR = Path(__file__).resolve().parent.parent
FRONTEND_DIR = BASE_DIR.parent / "frontend"
RUNNING_TESTS = "test" in sys.argv
RUNNING_ON_VERCEL = os.environ.get("VERCEL") == "1"
POSTGRES_URL_SCHEMES = ("postgres://", "postgresql://")


def load_env_file(env_path):
    if not env_path.exists():
        return

    for raw_line in env_path.read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue

        key, value = line.split("=", 1)
        key = key.strip()
        value = value.strip().strip('"').strip("'")
        if key:
            os.environ.setdefault(key, value)

env = environ.Env(
    DEBUG=(bool, False),
    EMAIL_USE_SSL=(bool, False),
    EMAIL_USE_TLS=(bool, False),
)

for env_path in (BASE_DIR / ".env", Path(__file__).resolve().parent / ".env"):
    load_env_file(env_path)


SECRET_KEY = env("SECRET_KEY", default="")
if not SECRET_KEY:
    if RUNNING_TESTS or RUNNING_ON_VERCEL:
        SECRET_KEY = "ettefoods-test-secret-key-change-before-production"
    else:
        raise ImproperlyConfigured("SECRET_KEY environment variable is required.")

DEBUG = env.bool("DEBUG", default=False)
IS_PRODUCTION = not DEBUG and not RUNNING_TESTS

default_allowed_hosts = ["localhost", "127.0.0.1", "testserver"] if not IS_PRODUCTION else []
ALLOWED_HOSTS = env.list("ALLOWED_HOSTS", default=default_allowed_hosts)
CSRF_TRUSTED_ORIGINS = env.list("CSRF_TRUSTED_ORIGINS", default=[])


TWILIO_ACCOUNT_SID = env("TWILIO_ACCOUNT_SID", default="")
TWILIO_AUTH_TOKEN = env("TWILIO_AUTH_TOKEN", default="")
TWILIO_PHONE_NUMBER = env("TWILIO_PHONE_NUMBER", default=env("TWILIO_FROM_NUMBER", default=""))
TWILIO_MESSAGING_SERVICE_SID = env("TWILIO_MESSAGING_SERVICE_SID", default="")

TERMII_API_KEY = env("TERMII_API_KEY", default="")
TERMII_SENDER_ID = env("TERMII_SENDER_ID", default="")

SITE_URL = env("SITE_URL", default="http://localhost:8000").rstrip("/")
CONTACT_EMAIL = env("CONTACT_EMAIL", default="ettefoodsng@gmail.com")
CONTACT_PHONE = env("CONTACT_PHONE", default="+2348064121009")
CONTACT_ADDRESS = env(
    "CONTACT_ADDRESS",
    default="50 Bishop T I Wokpor, Off Rukpokwu Police Checking point, Port Harcourt, Rivers",
)
ORDER_ALERT_EMAIL = env("ORDER_ALERT_EMAIL", default=CONTACT_EMAIL)
ORDER_ALERT_PHONE = env("ORDER_ALERT_PHONE", default=CONTACT_PHONE)
BANK_NAME = env("BANK_NAME", default="Test Bank" if RUNNING_TESTS else "")
BANK_ACCOUNT_NAME = env(
    "BANK_ACCOUNT_NAME",
    default="EtteFoods Test Account" if RUNNING_TESTS else "",
)
BANK_ACCOUNT_NUMBER = env("BANK_ACCOUNT_NUMBER", default="0000000000" if RUNNING_TESTS else "")


INSTALLED_APPS = [
    "django.contrib.admin",
    "django.contrib.auth",
    "django.contrib.contenttypes",
    "django.contrib.sessions",
    "django.contrib.messages",
    "django.contrib.staticfiles",
    "django.contrib.humanize",
    "pages",
    "store",
    "cart",
    "orders",
    "accounts",
    "dashboard",
]

AUTH_USER_MODEL = "accounts.CustomerUser"

MIDDLEWARE = [
    "django.middleware.security.SecurityMiddleware",
    "django.contrib.sessions.middleware.SessionMiddleware",
    "django.middleware.common.CommonMiddleware",
    "django.middleware.csrf.CsrfViewMiddleware",
    "django.contrib.auth.middleware.AuthenticationMiddleware",
    "django.contrib.messages.middleware.MessageMiddleware",
    "django.middleware.clickjacking.XFrameOptionsMiddleware",
]

if not RUNNING_TESTS:
    MIDDLEWARE.insert(1, "whitenoise.middleware.WhiteNoiseMiddleware")

ROOT_URLCONF = "ettefoods.urls"

TEMPLATES = [
    {
        "BACKEND": "django.template.backends.django.DjangoTemplates",
        "DIRS": [FRONTEND_DIR / "templates"],
        "APP_DIRS": True,
        "OPTIONS": {
            "context_processors": [
                "django.template.context_processors.debug",
                "django.template.context_processors.request",
                "django.contrib.auth.context_processors.auth",
                "django.contrib.messages.context_processors.messages",
                "store.context_processors.categories_processor",
                "cart.context_processors.cart_count",
                "dashboard.context_processors.dashboard_shell",
            ],
        },
    },
]

WSGI_APPLICATION = "ettefoods.wsgi.application"
ASGI_APPLICATION = "ettefoods.asgi.application"


if RUNNING_TESTS:
    default_database_url = env(
        "TEST_DATABASE_URL",
        default=f"sqlite:///{BASE_DIR / 'db.sqlite3'}",
    )
else:
    default_database_url = env("DATABASE_URL", default="")
    if not default_database_url and RUNNING_ON_VERCEL:
        default_database_url = f"sqlite:///{BASE_DIR / 'db.sqlite3'}"
    elif not default_database_url:
        raise ImproperlyConfigured("DATABASE_URL environment variable is required outside tests.")
    if not RUNNING_ON_VERCEL and not default_database_url.startswith(POSTGRES_URL_SCHEMES):
        raise ImproperlyConfigured("DATABASE_URL must point to a PostgreSQL database outside tests.")

DATABASES = {
    "default": dj_database_url.parse(
        default_database_url,
        conn_max_age=env.int("DATABASE_CONN_MAX_AGE", default=60),
        ssl_require=IS_PRODUCTION and default_database_url.startswith("postgres"),
    )
}


REDIS_URL = env("REDIS_URL", default="")
SESSION_USE_CACHE = env.bool("SESSION_USE_CACHE", default=False)
if REDIS_URL:
    CACHES = {
        "default": {
            "BACKEND": "django_redis.cache.RedisCache",
            "LOCATION": REDIS_URL,
            "OPTIONS": {
                "CLIENT_CLASS": "django_redis.client.DefaultClient",
                "CONNECTION_POOL_KWARGS": {"max_connections": 100},
                "COMPRESSOR": "django_redis.compressors.zlib.ZlibCompressor",
            },
            "KEY_PREFIX": "ettefoods",
            "TIMEOUT": 300,
        }
    }
else:
    CACHES = {
        "default": {
            "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
            "LOCATION": "ettefoods-local-cache",
            "TIMEOUT": 300,
        }
    }

SESSION_ENGINE = "django.contrib.sessions.backends.db"
if REDIS_URL and SESSION_USE_CACHE:
    SESSION_ENGINE = "django.contrib.sessions.backends.cache"
    SESSION_CACHE_ALIAS = "default"


AUTH_PASSWORD_VALIDATORS = [
    {
        "NAME": "django.contrib.auth.password_validation.UserAttributeSimilarityValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.MinimumLengthValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.CommonPasswordValidator",
    },
    {
        "NAME": "django.contrib.auth.password_validation.NumericPasswordValidator",
    },
]


LANGUAGE_CODE = "en-us"
TIME_ZONE = env("TIME_ZONE", default="Africa/Lagos")
USE_I18N = True
USE_TZ = True


SENDGRID_API_KEY = env("SENDGRID_API_KEY", default="")
EMAIL_BACKEND = env("EMAIL_BACKEND", default="django.core.mail.backends.smtp.EmailBackend")
EMAIL_HOST = env("EMAIL_HOST", default="smtp.sendgrid.net" if SENDGRID_API_KEY else "localhost")
EMAIL_PORT = env.int("EMAIL_PORT", default=587 if SENDGRID_API_KEY else 25)
EMAIL_HOST_USER = env("EMAIL_HOST_USER", default="apikey" if SENDGRID_API_KEY else "")
EMAIL_HOST_PASSWORD = env("EMAIL_HOST_PASSWORD", default=SENDGRID_API_KEY)
EMAIL_USE_SSL = env.bool("EMAIL_USE_SSL", default=False)
EMAIL_USE_TLS = env.bool("EMAIL_USE_TLS", default=bool(SENDGRID_API_KEY))
EMAIL_TIMEOUT = env.int("EMAIL_TIMEOUT", default=30)
DEFAULT_FROM_EMAIL = env("DEFAULT_FROM_EMAIL", default="no-reply@ettefoods.com")
SERVER_EMAIL = env("SERVER_EMAIL", default=DEFAULT_FROM_EMAIL)


STATIC_URL = "/static/"
STATIC_ROOT = FRONTEND_DIR / "staticfiles"
STATICFILES_DIRS = [FRONTEND_DIR / "static"]
STORAGES = {
    "default": {
        "BACKEND": "django.core.files.storage.FileSystemStorage",
    },
    "staticfiles": {
        "BACKEND": (
            "django.contrib.staticfiles.storage.StaticFilesStorage"
            if RUNNING_TESTS
            else "whitenoise.storage.CompressedManifestStaticFilesStorage"
        ),
    },
}

MEDIA_URL = "/media/"
MEDIA_ROOT = BASE_DIR / "media"

LOGIN_URL = "accounts:login"
LOGIN_REDIRECT_URL = "/"
CART_SESSION_ID = "cart"


PAYSTACK_PUBLIC_KEY = env("PAYSTACK_PUBLIC_KEY", default="")
PAYSTACK_SECRET_KEY = env("PAYSTACK_SECRET_KEY", default="")
FLUTTERWAVE_PUBLIC_KEY = env("FLUTTERWAVE_PUBLIC_KEY", default="")
FLUTTERWAVE_SECRET_KEY = env("FLUTTERWAVE_SECRET_KEY", default="")


CELERY_BROKER_URL = "" if RUNNING_TESTS else env("CELERY_BROKER_URL", default=REDIS_URL)
CELERY_RESULT_BACKEND = "" if RUNNING_TESTS else env(
    "CELERY_RESULT_BACKEND",
    default=CELERY_BROKER_URL,
)
CELERY_TASK_ALWAYS_EAGER = env.bool("CELERY_TASK_ALWAYS_EAGER", default=RUNNING_TESTS)
CELERY_TASK_EAGER_PROPAGATES = env.bool("CELERY_TASK_EAGER_PROPAGATES", default=RUNNING_TESTS)


SECURE_PROXY_SSL_HEADER = ("HTTP_X_FORWARDED_PROTO", "https")
SECURE_SSL_REDIRECT = env.bool("SECURE_SSL_REDIRECT", default=IS_PRODUCTION)
SESSION_COOKIE_SECURE = env.bool("SESSION_COOKIE_SECURE", default=IS_PRODUCTION)
CSRF_COOKIE_SECURE = env.bool("CSRF_COOKIE_SECURE", default=IS_PRODUCTION)
SECURE_HSTS_SECONDS = env.int("SECURE_HSTS_SECONDS", default=31536000 if IS_PRODUCTION else 0)
SECURE_HSTS_INCLUDE_SUBDOMAINS = env.bool(
    "SECURE_HSTS_INCLUDE_SUBDOMAINS",
    default=IS_PRODUCTION,
)
SECURE_HSTS_PRELOAD = env.bool("SECURE_HSTS_PRELOAD", default=IS_PRODUCTION)
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_REFERRER_POLICY = env("SECURE_REFERRER_POLICY", default="same-origin")
SECURE_CROSS_ORIGIN_OPENER_POLICY = env(
    "SECURE_CROSS_ORIGIN_OPENER_POLICY",
    default="same-origin",
)
X_FRAME_OPTIONS = "DENY"


DEFAULT_AUTO_FIELD = "django.db.models.BigAutoField"
