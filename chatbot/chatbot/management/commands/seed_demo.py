from django.contrib.auth import get_user_model
from django.core.management.base import BaseCommand

from chatbot.models import KnowledgeRevision
from chatbot.services.knowledge_engine import knowledge_engine, read_raw_text

User = get_user_model()


class Command(BaseCommand):
    help = "Create default admin and student accounts and snapshot the initial campus_info.txt revision."

    def handle(self, *args, **options):
        admin_user, created_admin = User.objects.get_or_create(
            username="admin",
            defaults={
                "email": "admin@memc.tu.edu.np",
                "first_name": "Campus Admin",
                "is_staff": True,
                "is_superuser": True,
            },
        )
        if created_admin:
            admin_user.set_password("Admin@MMC2026")
            admin_user.save()
            self.stdout.write(self.style.SUCCESS("Created admin account: admin / Admin@MMC2026"))
        else:
            self.stdout.write("Admin account 'admin' already exists.")

        student_user, created_student = User.objects.get_or_create(
            username="student",
            defaults={
                "email": "student@example.com",
                "first_name": "Sample Student",
                "is_staff": False,
                "is_superuser": False,
            },
        )
        if created_student:
            student_user.set_password("Student@MMC2026")
            student_user.save()
            self.stdout.write(self.style.SUCCESS("Created student account: student / Student@MMC2026"))
        else:
            self.stdout.write("Student account 'student' already exists.")

        if not KnowledgeRevision.objects.exists():
            raw = read_raw_text()
            stats = knowledge_engine.get_file_stats()
            if raw.strip():
                KnowledgeRevision.objects.create(
                    edited_by=admin_user,
                    content=raw,
                    note="Initial Mechi Multiple Campus guide",
                    char_count=stats["char_count"],
                    section_count=stats["section_count"],
                )
                self.stdout.write(
                    self.style.SUCCESS(
                        f"Saved initial knowledge revision ({stats['section_count']} sections, {stats['course_count']} courses)."
                    )
                )
