# SuperStore — Complete Ready-to-Run Django Project

This is a COMPLETE Django project, including manage.py and the settings
package. Nothing needs to be merged or copied — just install dependencies
and run migrations.

## This was tested end-to-end before delivery
- makemigrations / migrate: all 5 custom apps confirmed working
- Homepage, category page, login, register, admin: all return real
  rendered HTML (verified with automated requests, not just "should work")

## Setup (5 commands)

```
python -m venv venv
venv\Scripts\activate          (Windows)   or   source venv/bin/activate   (Mac/Linux)
pip install -r requirements.txt
python manage.py migrate
python manage.py createsuperuser
python manage.py runserver
```

Then visit:
- http://127.0.0.1:8000/admin/ — log in, add Categories (Grocery, Cosmetics)
  and a few Products under each
- http://127.0.0.1:8000/ — your storefront

## Local environment configuration

No `.env` file or Django secret key is included in Git. Create a local
`.env` file (it is ignored by `.gitignore`) with a newly generated
`SECRET_KEY`, `DEBUG`, and any payment credentials you need. Generate a
key with:

```
python -c "from django.core.management.utils import get_random_secret_key; print(get_random_secret_key())"
```

Set the returned value as `SECRET_KEY` in `.env`. Use sandbox merchant
credentials for payment testing. If a secret was ever committed to Git,
rotate it; removing it from the latest revision does not remove it from
repository history.

## Known placeholders to swap before demoing
- `static/images/icons/jazzcash-logo.png` / `easypaisa-logo.png` — text
  badges I generated, not the real trademarked logos
- `static/images/banners/*.jpg`, `static/images/categories/*.jpg` —
  generated placeholder graphics, not real photography
- No products are seeded — add them via `/admin/` after creating your
  superuser

## App overview
| App | Responsibility |
|---|---|
| `accounts` | Register, login, logout, profile, order history |
| `store` | Category (with subcategories), Product, home/category/detail/search |
| `cart` | Session-linked-to-user cart, AJAX add/update/remove |
| `orders` | Checkout, Order + OrderItem, order status polling |
| `payments` | JazzCash + EasyPaisa hash generation, redirect, callback verification |
