from django.contrib import admin
from django.urls import include, path

admin.site.site_header = "Mechi Multiple Campus - Django Admin"
admin.site.site_title = "MMC Admin"
admin.site.index_title = "Site Administration"

urlpatterns = [
    path("admin/", admin.site.urls),
    path("", include("chatbot.urls")),
]
