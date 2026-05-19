from django.conf import settings

from .models import Category

def categories_processor(request):
    return {
        "nav_categories": Category.objects.all(),
        "site_contact": {
            "email": settings.CONTACT_EMAIL,
            "phone": settings.CONTACT_PHONE,
            "address": settings.CONTACT_ADDRESS,
        },
    }
