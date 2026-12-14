# POS and Sales Monitoring

This is a Django web application that uses Django authentication, HTML templates,
and SQLite (`db.sqlite3`) for product, inventory, and sales data.

## Run locally

From this folder, run:

```powershell
python -m pip install -r requirements.txt
python Jayson.py migrate
python Jayson.py createsuperuser
python Jayson.py runserver 127.0.0.1:8000
```

Open `http://127.0.0.1:8000/` and sign in with the superuser account. Django
enforces a 12-character minimum password, and the POS pages are restricted to
staff accounts. Use **Admin profile** in the top navigation to review the
account and change its password. The login and password-change forms have
show-password toggles. The dashboard warns when stock falls below 10 units.
The initial database migration adds a starter grocery catalog; update its
sample prices and stock in Products before use.
Sales reports can be filtered by date and exported as CSV.

The app creates a local `.django_secret` key and `db.sqlite3` database on first
use. Keep both local and private. Django's development server is for local
development only; configure production secrets, allowed hosts, HTTPS, and a
production-grade deployment before exposing the app publicly.
