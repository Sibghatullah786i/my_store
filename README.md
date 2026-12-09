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

## About the included .env

A working `.env` is already included with a real generated `SECRET_KEY`
and placeholder JazzCash/EasyPaisa values. The site will run fine as-is
for browsing/admin — you'll only need real payment credentials when you
actually click through to the payment step. Replace the placeholder
values with your real merchant credentials when ready, and treat this
`.env` as private from that point on (don't commit it — already in
.gitignore).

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
