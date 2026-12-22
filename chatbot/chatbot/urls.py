from django.urls import path

from . import views

urlpatterns = [
    # Authentication
    path("login/", views.login_view, name="login"),
    path("register/", views.register_view, name="register"),
    path("logout/", views.logout_view, name="logout"),

    # User workspace
    path("", views.chat_view, name="chat"),
    path("chat/new/", views.new_chat_view, name="new_chat"),
    path("api/chat/", views.send_message_api, name="send_message_api"),
    path("courses/", views.courses_view, name="courses"),
    path("history/", views.history_view, name="history"),
    path("history/<int:session_id>/delete/", views.delete_session_view, name="delete_session"),

    # Custom Admin Panel
    path("admin-panel/", views.admin_dashboard_view, name="admin_dashboard"),
    path("admin-panel/tracing/", views.admin_tracing_view, name="admin_tracing"),
    path("admin-panel/users/", views.admin_users_view, name="admin_users"),
    path("admin-panel/users/<int:user_id>/", views.admin_user_detail_view, name="admin_user_detail"),
    path("admin-panel/knowledge/", views.admin_knowledge_view, name="admin_knowledge"),
    path(
        "admin-panel/knowledge/restore/<int:revision_id>/",
        views.admin_restore_revision_view,
        name="admin_restore_revision",
    ),
]
