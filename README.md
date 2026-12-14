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


## Phase 3 — Attendance and device foundation

- Institution-scoped manual attendance for students and staff.
- One attendance record per person, person type and date; duplicate submissions return HTTP 409.
- Daily attendance listing and summary counts.
- Institution-scoped attendance-device registry with one-time device-key display and key rotation.
- Authenticated generic device event receiver: `POST /api/v1/devices/push/{serial_number}` with `X-Device-Key` and a JSON `events` array (maximum 100 items).
- Device event metadata is stored without biometric templates; received events remain unprocessed until a tested person/PIN mapping and model-specific parser are implemented.
- Pages: `/attendance` and `/devices`.

### Important integration boundary

The Phase 3 receiver is a secure generic JSON event endpoint, **not yet a native ZKTeco ADMS protocol implementation**. ZKTeco terminals differ by model and firmware. Do not configure a physical terminal to point at this endpoint until the exact model/firmware protocol has been implemented and tested. No biometric templates are collected or stored.

### Before real attendance deployment

Run application/API tests against a staging database, add Alembic migrations, CSRF protection, rate limiting, backup/restore verification, audit coverage and a privacy/security review. Phase 3 is a development foundation; do not enter real student attendance data until those checks are complete.


## Phase 4 — Fees and Finance foundation

- Institution-scoped fee categories.
- Student invoices with invoice number, amount, due date and academic year.
- Manual payment records with cash, bank, mobile banking or other method labels.
- Partial/full payment balance calculation and finance summary.
- Finance workspace at `/finance`.

### Limitations and safety

This phase records payments manually; it does not connect to bKash, Nagad, Rocket, cards or any payment gateway. Do not collect or store card PINs, OTPs, passwords or mobile-wallet credentials. No accounting ledger, refunds, reconciliation or printable receipts are included yet. New SQLAlchemy tables currently rely on `create_all`; proper Alembic migrations and staging tests are required before production use.
