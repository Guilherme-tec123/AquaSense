# Auth Testing Playbook (AquaSense)

1. MongoDB: `db.users.find({role:"admin"})` must exist; password\_hash starts with `$2b$`. Indexes: users.email (unique), login\_attempts.identifier, password\_reset\_tokens.expires\_at (TTL).
2. API:

```
curl -c cookies.txt -X POST $URL/api/auth/login -H "Content-Type: application/json" -d '{"email":"admin@aquasense.com","password":"SENHA\_DE\_TESTE"}'
curl -b cookies.txt $URL/api/auth/me
```

Login returns user and sets access\_token + refresh\_token httpOnly cookies; /me returns the same user.
3. Data endpoints (/api/dashboard, /api/schedules, /api/irrigation/\*, /api/arduino/test, /api/economy, /api/summary, /api/summary/weekly, /api/alerts, /api/weather, /api/assistant) return 401 without auth and are scoped per user.
4. 5 wrong passwords for the same ip+email -> 429 for 15 min.
