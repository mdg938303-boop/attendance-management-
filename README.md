# Universal EduCloud — Phase 2

Phase 2 extends the Phase 1 foundation with institution-scoped campus, student and staff management.

## Included
- Campus create/list/edit/deactivate/delete (delete is blocked when linked records exist).
- Student create/list/edit/deactivate.
- Staff/teacher create/list/edit/deactivate.
- Institution-admin-only management screens and APIs.
- Tenant isolation: every query and foreign-key validation is scoped to the logged-in institution.
- Unique campus codes, admission numbers and employee IDs within each institution.
- Management screens: `/campuses`, `/students`, `/staff`.
- JSON APIs under `/api/v1/campuses`, `/api/v1/students`, and `/api/v1/staff`.

## Deploy
This branch is `phase-2-institution-management`. Review/merge its pull request into `main` to trigger the existing Render auto-deploy (if enabled). Existing Render environment variables and PostgreSQL database are reused.

## Notes
- New tables are created at application startup using SQLAlchemy metadata. Existing tables are not altered.
- This is a Phase 2 foundation, not a claim of full production readiness. Before real student records are entered, add Alembic migrations, CSRF protection for browser forms, rate limiting, automated tests, backups, privacy/consent workflows and a security review.
- Campus ID fields on the student/staff screens are optional numeric IDs; create campuses first and use their IDs.
- Student/staff “delete” actions deactivate records to preserve institutional records.
