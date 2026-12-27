# BloodBridge — Smart Blood Donation & Emergency Matching Platform

A donor-first demo with an animated intro, responsive frontend, Django donor accounts, email verification, and a donor dashboard for matching blood requests and requester contacts.

## Run locally

On macOS, double-click `start_demo.command` to install the requirements, create the database, and start the demo server. Or run the commands below:

```bash
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
python manage.py migrate
python manage.py runserver
```

Open http://127.0.0.1:8000. Donors can register at `/register/`; a 6-digit verification code is sent by email. Configure SMTP in `.env` to deliver real email. Sign in at `/login/` with email or phone. Blood requests are saved to `db.sqlite3` and appear in Django admin at `/admin/` (create an admin account with `python manage.py createsuperuser`).

## Donor dashboard

After signing in, open `/dashboard/` to see open requests for your blood group, requesters and phone numbers, and mark requests you can help with. Emergency requests include the requester’s name, phone, blood group, and hospital; verified donors with that exact blood group receive a dashboard alert.

## API

- `GET /api/health/` — service status
- `GET /api/requests/` — latest 100 requests
- `POST /api/requests/` — create a request with `blood_group` and `hospital`

The request form uses URL-encoded data and Django CSRF protection. JSON clients can send the same fields as JSON. Donor passwords require at least 8 characters, an uppercase letter, a number, and a special character. Email verification codes expire after 10 minutes and allow five attempts.

## PostgreSQL

The starter runs on SQLite by default. To use PostgreSQL, set `DATABASE_URL`, for example:

```bash
export DATABASE_URL='postgresql://postgres:password@localhost:5432/bloodbridge'
python manage.py migrate
```

Set `DJANGO_SECRET_KEY`, `DJANGO_DEBUG=0`, and `DJANGO_ALLOWED_HOSTS` before any public deployment. Authentication, donor matching, notification delivery, and hospital workflows are future features; this demo currently saves and lists blood requests only.

## Email setup

Brevo is the example provider. Its current Free plan includes up to 300 emails per day and transactional email. Create a Brevo account, activate transactional sending if requested, verify a sender address, then copy `.env.example` to `.env` and fill in the SMTP login and SMTP key from Brevo’s SMTP settings. `start_demo.command` loads `.env` automatically. The From address must be a verified sender. Without SMTP settings the development console backend prints the 6-digit code in the terminal. After configuration, verify delivery with `python manage.py sendtestemail your-address@example.com`.
