# Universal EduCloud — Phase 1 Foundation

বাংলা + English ভিত্তিক School, Madrasa & College SaaS platform-এর প্রথম foundation release।

## Phase 1-এ যা আছে
- Public landing page
- Institution self-registration
- Secure login/logout
- Institution-specific workspace
- Super Admin bootstrap via environment variables
- Multi-tenant foundation (`institution_id`)
- Super Admin-only institution listing API
- Audit log foundation
- Health endpoint
- Responsive mobile UI
- Render Blueprint ও PostgreSQL configuration

## এখনো যা নেই
Student/Teacher CRUD, Campus CRUD, ZKTeco integration, attendance processing, fees, exams, subscriptions, guardian portal — এগুলো পরবর্তী Phase।

## Render-এ Android ফোন থেকে Deploy

1. GitHub-এ নতুন repository তৈরি করুন: `universal-educloud`।
2. ZIP extract করে সব ফাইল ওই repository-তে upload করুন। GitHub mobile website বা GitHub app ব্যবহার করতে পারেন।
3. Render.com-এ লগইন করুন।
4. **New + → Blueprint** নির্বাচন করে GitHub repository connect করুন।
5. Render `render.yaml` পড়ে Web Service ও PostgreSQL database তৈরি করবে।
6. `SUPERADMIN_EMAIL` এবং `SUPERADMIN_PASSWORD` চাইলে নিজের আলাদা Admin credentials দিন।
7. Deploy শেষ হলে Render-এর দেওয়া `https://...onrender.com` URL খুলুন।
8. Super Admin credentials দিয়ে `/login`-এ লগইন করুন। নতুন প্রতিষ্ঠান `/register` থেকে রেজিস্ট্রেশন করতে পারবে।

> Render plan ও PostgreSQL pricing/availability সময়ের সঙ্গে বদলায়। Deploy করার আগে Render Dashboard-এ বর্তমান খরচ ও database plan দেখে নেবেন। Free web service sleep করতে পারে; production attendance-এর জন্য always-on service ব্যবহার করুন।

## Local Run (ঐচ্ছিক)
Python 3.11+:
```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn app.main:app --reload
```
তারপর `http://127.0.0.1:8000` খুলুন।

## API
- `GET /health`
- `GET /api/v1/me` (login required)
- `GET /api/v1/institutions` (super admin only)
- `GET /api/v1/audit-logs` (login required)
- Interactive API docs: `/docs`

## Important production checklist
- Render-এ `SECRET_KEY` generate করুন; কখনো public repository-তে secret রাখবেন না।
- Super Admin password শক্তিশালী ও অনন্য রাখুন।
- Production domain-এ HTTPS ব্যবহার করুন।
- Database backup চালু করুন।
- বাস্তব শিক্ষার্থীর তথ্য যোগ করার আগে Privacy Policy, Terms, consent, data retention ও access-control review সম্পন্ন করুন।
- এই Phase 1 foundation-এ CSRF hardening, email verification, password reset, rate limiting, formal migrations ও automated tests পরবর্তী hardening task হিসেবে বাকি আছে। Production-এ বড় পরিসরে ব্যবহারের আগে এগুলো সম্পন্ন করতে হবে।
