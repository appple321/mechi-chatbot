from django.contrib import admin

from .models import ChatMessage, ChatSession, KnowledgeRevision


class ChatMessageInline(admin.TabularInline):
    model = ChatMessage
    extra = 0
    readonly_fields = ("role", "user", "content", "source_section", "confidence", "is_matched", "created_at")
    can_delete = False


@admin.register(ChatSession)
class ChatSessionAdmin(admin.ModelAdmin):
    list_display = ("id", "title", "user", "message_count", "created_at", "updated_at")
    list_filter = ("created_at", "updated_at", "user")
    search_fields = ("title", "user__username", "user__email")
    readonly_fields = ("created_at", "updated_at")
    inlines = [ChatMessageInline]

    @admin.display(description="Messages")
    def message_count(self, obj):
        return obj.messages.count()


@admin.register(ChatMessage)
class ChatMessageAdmin(admin.ModelAdmin):
    list_display = ("id", "user", "role", "short_content", "source_section", "confidence", "is_matched", "created_at")
    list_filter = ("role", "is_matched", "source_section", "created_at")
    search_fields = ("content", "user__username", "source_section")
    readonly_fields = ("created_at",)

    @admin.display(description="Content")
    def short_content(self, obj):
        return obj.content[:80]


@admin.register(KnowledgeRevision)
class KnowledgeRevisionAdmin(admin.ModelAdmin):
    list_display = ("id", "edited_by", "note", "section_count", "char_count", "created_at")
    list_filter = ("created_at", "edited_by")
    search_fields = ("note", "content", "edited_by__username")
    readonly_fields = ("created_at", "char_count", "section_count")
