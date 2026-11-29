# OrgLegacy

**OrgLegacy** is a web-based institutional memory and leadership transition platform built with Django for student organizations. It preserves organizational continuity across Academic Years (A.Y.) by capturing event plans, post-event execution logs, supplier ratings, structured handover notes, and collective Executive sign-off for each leadership cycle.

## Core Architecture

- **Closed-Door Organizations**: Organizations are private by default and visible only to active members and alumni. New officers and members join the active Academic Year using 8-character single-use or limited-use join codes (`JoinCode`) issued by Executives or Committee Heads.
- **Per-Term Role Hierarchy (`Membership`)**:
  - **Executive**: Full authority within the active term, organization details, committees, join code issuance, member titles, handover sign-off initiation, and next-term Executive nominee slates.
  - **Committee Head**: Scoped to their assigned committee (events, event logs, committee join codes, committee handover notes, and collective sign-off participation).
  - **Member**: Contributes to committees/events, rates suppliers, volunteers for events, and views organization records.
- **Collective Handover & Archive**: Moving an active Academic Year to `PENDING_SIGNOFF` captures the incoming term dates and nominated incoming Executives (`TermPlan`). Every current Executive must sign off (`TermSignOff`). When the final signature lands, the outgoing term is sealed as `CLOSED` (permanent read-only archive), the new term opens as `ACTIVE`, and nominees are promoted into their incoming Executive seats.
- **Historical A.Y. Switching**: Active members and alumni can switch into any accessible `CLOSED` A.Y. via `?term=<id>` (or clickable archive shelf spines) to browse prior events, logs, notes, and committees in read-only mode.

## Project Apps

| App | Responsibility |
| --- | --- |
| `accounts` | Custom `User` model (with profile fields, base64 avatar storage, JSON notification preferences), `UserSession`, core domain models, signals, active-session middleware, and Django Admin (`appointment_note` enforcement for Emergency Executive recovery) |
| `landing` | Public landing page |
| `login` | Authentication, logout, and email password reset workflow (`password_reset` -> `password_reset_complete`) |
| `register` | Account registration with case-insensitive email uniqueness |
| `home` | Cross-organization dashboard, unlogged-event & sign-off attention queue (`/home/attention/`), and activity stream (`/home/activity/`) |
| `profile` | User profile editor, validated image-magic avatar upload/removal, contribution stats, and term shelf |
| `settings` | Password updates, active session tracking & remote sign-out, persisted notification channel preferences, JSON personal data export, and account deletion |
| `organizations` | Organization creation, Executive edit modal, dashboard hub, and clickable A.Y. archive shelf |
| `committees` | Committee creation, renaming, and archiving |
| `joincodes` | Join code generation, listing, and revocation |
| `join` | Rate-limited, row-locked atomic join code preview and redemption (`SELECT FOR UPDATE`) |
| `members` | Active roster, Executive title assignment modal, leave workflow (with mid-signoff Executive safety reset), and member removal |
| `events` | Event planning, committee/budget assignment, and volunteer join/leave toggles |
| `eventlogs` | Post-event reflection logs (`what_happened`, `challenges_lessons`) |
| `suppliers` | Shared vendor directory per organization |
| `ratings` | Per-user supplier 1–5 scoring (`RatingsOverview` join view & `UnratedSuppliers` subquery view) |
| `handovernotes` | Organization-wide and committee-scoped handover notes |
| `terms` | Next A.Y. `TermPlan` setup, incoming Executive nominee slate, and sign-off request |
| `signoffs` | Collective approval progress tracking and atomic term rollover on final vote |
| `archive` | Term-scoped archive search and global topbar search (`SELECT ... UNION` / multi-entity lookup) |
| `notifications` | Topbar notification bell context, read/unread state, deep-link routing, and preference-aware email dispatch |
| `shared` | Permissions/access resolver (`OrgRoleRequiredMixin`), queries/selectors, notification dispatcher, volunteer helper, and custom error templates (`403`, `404`, `500`) |

## Tech Stack

- **Backend**: Django 6.1, Python 3.12+
- **Database**: PostgreSQL / Supabase via `psycopg` (`DATABASE_URL`), with automatic SQLite fallback when `DATABASE_URL` is unset
- **Frontend**: Server-rendered Django templates styled with custom CSS design tokens ("The Ledger" editorial paper/charcoal/crimson/kraft theme in `static/css/shared/shared.css`) and modular vanilla JavaScript
- **Timezone**: `Asia/Manila`

## Setup & Local Development

1. Create and activate a virtual environment, then install dependencies:

   ```bash
   python3 -m venv venv
   source venv/bin/activate
   pip install -r requirements.txt
   ```

2. Configure environment variables:

   ```bash
   cp .env.example .env
   ```

   Edit `.env` to set `SECRET_KEY`, `DEBUG=True` (for local dev), `ALLOWED_HOSTS`, `DATABASE_URL` (leave empty for local SQLite or set a PostgreSQL/Supabase URI), and SMTP `EMAIL_*` settings if sending real emails.

3. Apply migrations and optionally create a superuser:

   ```bash
   python manage.py migrate
   python manage.py createsuperuser
   python manage.py runserver
   ```

## Running Tests & Checks

If `.env` points `DATABASE_URL` at a managed PostgreSQL/Supabase instance, run the test suite against an isolated SQLite database so tests never touch your remote database:

```bash
venv/bin/python -c "
import os, sys, tempfile, types
tmpdir = tempfile.mkdtemp()
import config.settings as base
mod = types.ModuleType('test_settings')
for k in dir(base):
    if k.isupper():
        setattr(mod, k, getattr(base, k))
mod.DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': os.path.join(tmpdir, 'db.sqlite3'),
        'OPTIONS': {'timeout': 20, 'transaction_mode': 'IMMEDIATE'},
        'TEST': {'NAME': os.path.join(tmpdir, 'test_db.sqlite3')},
    }
}
sys.modules['test_settings'] = mod
os.environ['DJANGO_SETTINGS_MODULE'] = 'test_settings'
from django.core.management import execute_from_command_line
execute_from_command_line(['manage.py', 'test', '--verbosity=2'])
"
```

System and deployment checks:

```bash
venv/bin/python manage.py check
venv/bin/python manage.py makemigrations --check --dry-run
```

## Production Notes

- `DEBUG` defaults to `False` when `DEBUG` is unset in `.env`.
- In production (`DEBUG=False`), configure a strong `SECRET_KEY`, explicit `ALLOWED_HOSTS`, `CSRF_TRUSTED_ORIGINS` (matching your HTTPS domain), and SMTP credentials (`EMAIL_HOST`, `EMAIL_PORT`, `EMAIL_HOST_USER`, `EMAIL_HOST_PASSWORD`, `EMAIL_USE_TLS`, `DEFAULT_FROM_EMAIL`).
- HTTPS security headers (`SECURE_SSL_REDIRECT`, `SESSION_COOKIE_SECURE`, `CSRF_COOKIE_SECURE`, `SECURE_HSTS_SECONDS`) are enabled automatically whenever `DEBUG=False` and `SECURE_SSL_REDIRECT` is not explicitly disabled.
