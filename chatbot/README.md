# Mechi Multiple Campus Chatbot (Django)

A minimal Django web application featuring a chatbot powered by an editable plain-text knowledge file (`data/campus_info.txt`) based on the Mechi Multiple Campus academic guide.

## Features

- **Editable text-file knowledge base (`data/campus_info.txt`)**: Edit directly on disk or from **Admin Panel -> Knowledge Base (TXT)**. Changes reload immediately with no server restart and keep revision history with one-click restore.
- **Interactive suggestions**: Suggested programmes (auto-parsed from `campus_info.txt`), suggested questions, and dynamic follow-up question chips below each reply.
- **Minimal UI**: Soft neutral palette with no harsh colors and no emojis.
- **User accounts & history**: Registration, sign in, sign out, searchable conversation history, session resume, and session deletion.
- **Admin panel & tracing**: Overview metrics, user directory, per-user conversation trace, filterable question/answer tracing table (by user, matched/unmatched status, source section, and search), and direct access to built-in **Django Admin** (`/admin/`).

## Default Accounts

- **Admin**: `admin` / `Admin@MMC2026`
- **Sample Student**: `student` / `Student@MMC2026`

Change these passwords before deploying publicly.

## Quick Start

```bash
py manage.py migrate
py manage.py seed_demo
py manage.py runserver
```

Then open:

- App & Chat: `http://127.0.0.1:8000/`
- Courses Directory: `http://127.0.0.1:8000/courses/`
- User History: `http://127.0.0.1:8000/history/`
- Admin Panel (tracing & TXT editor): `http://127.0.0.1:8000/admin-panel/`
- Django Admin: `http://127.0.0.1:8000/admin/`

## Running Tests

```bash
py manage.py test
```
