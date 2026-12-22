from __future__ import annotations

import json
from functools import wraps

from django.contrib import messages
from django.contrib.auth import get_user_model, login, logout
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Max, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_POST

from .forms import AdminCreateUserForm, KnowledgeEditForm, LoginForm, RegisterForm
from .models import ChatMessage, ChatSession, KnowledgeRevision
from .services.knowledge_engine import (
    knowledge_engine,
    read_raw_text,
    save_raw_text,
)

User = get_user_model()


def is_admin_user(user) -> bool:
    return bool(user.is_authenticated and (user.is_staff or user.is_superuser))


def admin_required(view_func):
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_authenticated:
            return redirect(f"{reverse('login')}?next={request.path}")
        if not is_admin_user(request.user):
            messages.error(request, "Administrator access is required to view that page.")
            return redirect("chat")
        return view_func(request, *args, **kwargs)

    return _wrapped


def _get_or_create_active_session(user, session_id: int | None = None) -> ChatSession:
    if session_id:
        session = ChatSession.objects.filter(pk=session_id, user=user).first()
        if session:
            return session
    return ChatSession.objects.create(user=user, title="New conversation")


def login_view(request):
    if request.user.is_authenticated:
        return redirect("chat")

    form = LoginForm(request, data=request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.get_user()
        login(request, user)
        next_url = request.GET.get("next") or request.POST.get("next")
        if next_url and next_url.startswith("/"):
            return redirect(next_url)
        return redirect("chat")

    return render(
        request,
        "auth/login.html",
        {
            "form": form,
            "next": request.GET.get("next", ""),
        },
    )


def register_view(request):
    if request.user.is_authenticated:
        return redirect("chat")

    form = RegisterForm(request.POST or None)
    if request.method == "POST" and form.is_valid():
        user = form.save()
        login(request, user)
        messages.success(request, "Your account has been created. Welcome to the campus assistant.")
        return redirect("chat")

    return render(request, "auth/register.html", {"form": form})


@require_POST
def logout_view(request):
    logout(request)
    messages.info(request, "You have been signed out.")
    return redirect("login")


@login_required
def chat_view(request):
    session_param = request.GET.get("session")
    session: ChatSession | None = None
    if session_param and session_param.isdigit():
        session = ChatSession.objects.filter(pk=int(session_param), user=request.user).first()

    if session is None:
        session = ChatSession.objects.filter(user=request.user).order_by("-updated_at").first()
        if session is None:
            session = ChatSession.objects.create(user=request.user, title="New conversation")

    chat_messages = list(session.messages.all())
    recent_sessions = list(
        ChatSession.objects.filter(user=request.user)
        .annotate(msg_count=Count("messages"))
        .order_by("-updated_at")[:8]
    )

    courses = knowledge_engine.get_suggested_courses()
    suggested_questions = knowledge_engine.get_suggested_questions(limit=8)

    return render(
        request,
        "chatbot/chat.html",
        {
            "active_session": session,
            "chat_messages": chat_messages,
            "recent_sessions": recent_sessions,
            "suggested_courses": courses,
            "suggested_questions": suggested_questions,
            "kb_stats": knowledge_engine.get_file_stats(),
        },
    )


@login_required
@require_POST
def new_chat_view(request):
    session = ChatSession.objects.create(user=request.user, title="New conversation")
    return redirect(f"{reverse('chat')}?session={session.pk}")


@login_required
@require_POST
def send_message_api(request):
    try:
        payload = json.loads(request.body.decode("utf-8"))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({"error": "Invalid JSON request."}, status=400)

    question = (payload.get("message") or "").strip()
    if not question:
        return JsonResponse({"error": "Please enter a question."}, status=400)
    if len(question) > 1000:
        return JsonResponse({"error": "Question is too long (maximum 1000 characters)."}, status=400)

    raw_session_id = payload.get("session_id")
    session_id = int(raw_session_id) if str(raw_session_id).isdigit() else None
    session = _get_or_create_active_session(request.user, session_id=session_id)

    user_msg = ChatMessage.objects.create(
        session=session,
        user=request.user,
        role=ChatMessage.ROLE_USER,
        content=question,
        is_matched=True,
    )

    # Set session title from the first user question.
    if session.title == "New conversation":
        short_title = " ".join(question.split())[:72]
        if short_title:
            session.title = short_title
            session.save(update_fields=["title", "updated_at"])
    else:
        session.save(update_fields=["updated_at"])

    result = knowledge_engine.answer_question(question)

    bot_msg = ChatMessage.objects.create(
        session=session,
        user=request.user,
        role=ChatMessage.ROLE_ASSISTANT,
        content=result["answer"],
        source_section=result["source_section"],
        confidence=result["confidence"],
        is_matched=result["is_matched"],
    )

    # Mirror match status onto the user question row so admin tracing filters stay exact.
    user_msg.source_section = result["source_section"]
    user_msg.confidence = result["confidence"]
    user_msg.is_matched = result["is_matched"]
    user_msg.save(update_fields=["source_section", "confidence", "is_matched"])

    return JsonResponse(
        {
            "session_id": session.pk,
            "session_title": session.title,
            "user_message": {
                "id": user_msg.pk,
                "content": user_msg.content,
                "created_at": user_msg.created_at.strftime("%H:%M"),
            },
            "assistant_message": {
                "id": bot_msg.pk,
                "content": bot_msg.content,
                "source_section": bot_msg.source_section,
                "confidence": bot_msg.confidence,
                "is_matched": bot_msg.is_matched,
                "created_at": bot_msg.created_at.strftime("%H:%M"),
            },
            "suggestions": result.get("suggestions", []),
        }
    )


@login_required
def courses_view(request):
    courses = knowledge_engine.get_suggested_courses()
    grouped: dict[str, list[dict[str, str]]] = {}
    for course in courses:
        grouped.setdefault(course["faculty"], []).append(course)

    return render(
        request,
        "chatbot/courses.html",
        {
            "grouped_courses": grouped,
            "total_courses": len(courses),
        },
    )


@login_required
def history_view(request):
    query = (request.GET.get("q") or "").strip()
    sessions_qs = (
        ChatSession.objects.filter(user=request.user)
        .annotate(
            question_count=Count("messages", filter=Q(messages__role=ChatMessage.ROLE_USER))
        )
        .filter(question_count__gt=0)
        .order_by("-updated_at")
    )
    if query:
        sessions_qs = sessions_qs.filter(
            Q(title__icontains=query) | Q(messages__content__icontains=query)
        ).distinct()

    paginator = Paginator(sessions_qs, 15)
    page_obj = paginator.get_page(request.GET.get("page"))

    selected_id = request.GET.get("view")
    selected_session = None
    selected_messages = []
    if selected_id and selected_id.isdigit():
        selected_session = ChatSession.objects.filter(pk=int(selected_id), user=request.user).first()
        if selected_session:
            selected_messages = list(selected_session.messages.all())

    return render(
        request,
        "chatbot/history.html",
        {
            "page_obj": page_obj,
            "query": query,
            "selected_session": selected_session,
            "selected_messages": selected_messages,
        },
    )


@login_required
@require_POST
def delete_session_view(request, session_id: int):
    session = get_object_or_404(ChatSession, pk=session_id, user=request.user)
    session.delete()
    messages.success(request, "Conversation removed from your history.")
    return redirect("history")


# ---------------------------------------------------------------------------
# Custom Admin Panel (Staff / Superuser only)
# ---------------------------------------------------------------------------


@admin_required
def admin_dashboard_view(request):
    user_questions_qs = ChatMessage.objects.filter(role=ChatMessage.ROLE_USER)
    total_users = User.objects.count()
    total_sessions = ChatSession.objects.filter(messages__role=ChatMessage.ROLE_USER).distinct().count()
    total_questions = user_questions_qs.count()
    matched_questions = user_questions_qs.filter(is_matched=True).count()
    unmatched_questions = user_questions_qs.filter(is_matched=False).count()

    recent_questions = (
        user_questions_qs.select_related("user", "session").order_by("-created_at")[:10]
    )
    unmatched_recent = (
        user_questions_qs.filter(is_matched=False)
        .select_related("user", "session")
        .order_by("-created_at")[:6]
    )
    top_topics = (
        user_questions_qs.exclude(source_section="")
        .values("source_section")
        .annotate(total=Count("id"))
        .order_by("-total")[:6]
    )
    active_users = (
        User.objects.annotate(
            q_count=Count("chat_messages", filter=Q(chat_messages__role=ChatMessage.ROLE_USER)),
            last_q=Max("chat_messages__created_at"),
        )
        .order_by("-q_count", "-last_login")[:6]
    )

    return render(
        request,
        "admin_panel/dashboard.html",
        {
            "active_tab": "dashboard",
            "stats": {
                "total_users": total_users,
                "total_sessions": total_sessions,
                "total_questions": total_questions,
                "matched_questions": matched_questions,
                "unmatched_questions": unmatched_questions,
            },
            "kb_stats": knowledge_engine.get_file_stats(),
            "recent_questions": recent_questions,
            "unmatched_recent": unmatched_recent,
            "top_topics": top_topics,
            "active_users": active_users,
        },
    )


@admin_required
def admin_tracing_view(request):
    query = (request.GET.get("q") or "").strip()
    user_filter = (request.GET.get("user") or "").strip()
    status_filter = (request.GET.get("status") or "").strip()
    section_filter = (request.GET.get("section") or "").strip()

    questions_qs = ChatMessage.objects.filter(role=ChatMessage.ROLE_USER).select_related("user", "session")

    if query:
        questions_qs = questions_qs.filter(
            Q(content__icontains=query) | Q(source_section__icontains=query) | Q(user__username__icontains=query)
        )
    if user_filter and user_filter.isdigit():
        questions_qs = questions_qs.filter(user_id=int(user_filter))
    if status_filter == "matched":
        questions_qs = questions_qs.filter(is_matched=True)
    elif status_filter == "unmatched":
        questions_qs = questions_qs.filter(is_matched=False)
    if section_filter:
        questions_qs = questions_qs.filter(source_section=section_filter)

    questions_qs = questions_qs.order_by("-created_at", "-id")
    paginator = Paginator(questions_qs, 20)
    page_obj = paginator.get_page(request.GET.get("page"))

    # Pair each user question with its immediate assistant reply in the same session.
    session_ids = {m.session_id for m in page_obj.object_list}
    reply_map: dict[tuple[int, int], ChatMessage] = {}
    if session_ids:
        all_msgs = ChatMessage.objects.filter(session_id__in=session_ids).order_by("session_id", "created_at", "id")
        prev_user: dict[int, ChatMessage] = {}
        for msg in all_msgs:
            if msg.role == ChatMessage.ROLE_USER:
                prev_user[msg.session_id] = msg
            elif msg.role == ChatMessage.ROLE_ASSISTANT and msg.session_id in prev_user:
                u_msg = prev_user.pop(msg.session_id)
                reply_map[(msg.session_id, u_msg.id)] = msg

    trace_rows = [
        {"question": q_msg, "reply": reply_map.get((q_msg.session_id, q_msg.id))}
        for q_msg in page_obj.object_list
    ]

    all_users = User.objects.order_by("username")
    all_sections = (
        ChatMessage.objects.filter(role=ChatMessage.ROLE_USER)
        .exclude(source_section="")
        .values_list("source_section", flat=True)
        .distinct()
        .order_by("source_section")
    )

    return render(
        request,
        "admin_panel/tracing.html",
        {
            "active_tab": "tracing",
            "page_obj": page_obj,
            "trace_rows": trace_rows,
            "all_users": all_users,
            "all_sections": all_sections,
            "filters": {
                "q": query,
                "user": user_filter,
                "status": status_filter,
                "section": section_filter,
            },
        },
    )


@admin_required
def admin_users_view(request):
    create_form = AdminCreateUserForm(request.POST or None)
    if request.method == "POST":
        if "create_user" in request.POST and create_form.is_valid():
            new_user = create_form.save()
            messages.success(request, f"Created account for {new_user.username}.")
            return redirect("admin_users")
        if "toggle_active" in request.POST:
            target_id = request.POST.get("user_id")
            target = get_object_or_404(User, pk=target_id)
            if target == request.user:
                messages.error(request, "You cannot deactivate your own account.")
            else:
                target.is_active = not target.is_active
                target.save(update_fields=["is_active"])
                state = "activated" if target.is_active else "deactivated"
                messages.success(request, f"User {target.username} has been {state}.")
            return redirect("admin_users")

    users_qs = User.objects.annotate(
        session_count=Count("chat_sessions", distinct=True),
        question_count=Count("chat_messages", filter=Q(chat_messages__role=ChatMessage.ROLE_USER), distinct=True),
        unmatched_count=Count(
            "chat_messages",
            filter=Q(chat_messages__role=ChatMessage.ROLE_USER, chat_messages__is_matched=False),
            distinct=True,
        ),
        last_activity=Max("chat_messages__created_at"),
    ).order_by("-is_staff", "username")

    return render(
        request,
        "admin_panel/users.html",
        {
            "active_tab": "users",
            "users_list": users_qs,
            "create_form": create_form,
        },
    )


@admin_required
def admin_user_detail_view(request, user_id: int):
    target_user = get_object_or_404(User, pk=user_id)
    sessions = (
        ChatSession.objects.filter(user=target_user)
        .prefetch_related("messages")
        .annotate(question_count=Count("messages", filter=Q(messages__role=ChatMessage.ROLE_USER)))
        .order_by("-updated_at")
    )
    total_questions = ChatMessage.objects.filter(user=target_user, role=ChatMessage.ROLE_USER).count()
    unmatched_count = ChatMessage.objects.filter(
        user=target_user, role=ChatMessage.ROLE_USER, is_matched=False
    ).count()

    return render(
        request,
        "admin_panel/user_detail.html",
        {
            "active_tab": "users",
            "target_user": target_user,
            "sessions": sessions,
            "total_questions": total_questions,
            "unmatched_count": unmatched_count,
        },
    )


@admin_required
def admin_knowledge_view(request):
    if request.method == "POST":
        form = KnowledgeEditForm(request.POST)
        if form.is_valid():
            new_content = form.cleaned_data["content"]
            note = form.cleaned_data["note"].strip() or "Updated via admin panel"
            stats = save_raw_text(new_content)
            KnowledgeRevision.objects.create(
                edited_by=request.user,
                content=new_content.replace("\r\n", "\n").replace("\r", "\n"),
                note=note,
                char_count=stats["char_count"],
                section_count=stats["section_count"],
            )
            messages.success(
                request,
                f"Saved campus_info.txt ({stats['section_count']} sections, {stats['course_count']} courses detected). Chatbot updated immediately.",
            )
            return redirect("admin_knowledge")
    else:
        form = KnowledgeEditForm(initial={"content": read_raw_text()})

    sections = knowledge_engine.get_sections()
    revisions = KnowledgeRevision.objects.select_related("edited_by").order_by("-created_at", "-id")[:12]

    return render(
        request,
        "admin_panel/knowledge.html",
        {
            "active_tab": "knowledge",
            "form": form,
            "kb_stats": knowledge_engine.get_file_stats(),
            "sections": sections,
            "revisions": revisions,
        },
    )


@admin_required
@require_POST
def admin_restore_revision_view(request, revision_id: int):
    revision = get_object_or_404(KnowledgeRevision, pk=revision_id)
    stats = save_raw_text(revision.content)
    KnowledgeRevision.objects.create(
        edited_by=request.user,
        content=revision.content,
        note=f"Restored from revision #{revision.pk}",
        char_count=stats["char_count"],
        section_count=stats["section_count"],
    )
    messages.success(request, f"Restored revision #{revision.pk} into campus_info.txt.")
    return redirect("admin_knowledge")
