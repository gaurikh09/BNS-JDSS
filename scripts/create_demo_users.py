"""Create one demo user of every role for development testing."""
import os, sys
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent.parent))
os.environ.setdefault("DJANGO_SETTINGS_MODULE", "config.settings.dev")
import django; django.setup()
from apps.accounts.models import User, UserRole

USERS = [
    ("admin",       "admin@bns.example",       UserRole.ADMIN,       "Admin@2024!"),
    ("prosecution", "pros@bns.example",        UserRole.PROSECUTION, "Pros@2024!"),
    ("defence",     "def@bns.example",         UserRole.DEFENCE,     "Def@2024!"),
    ("reviewer",    "reviewer@bns.example",    UserRole.REVIEWER,    "Rev@2024!"),
    ("researcher",  "research@bns.example",    UserRole.RESEARCH,    "Res@2024!"),
]
for uname, email, role, pwd in USERS:
    u, created = User.objects.get_or_create(
        username=uname,
        defaults={"email": email, "role": role,
                  "first_name": uname.title(), "last_name": "(Demo)"}
    )
    u.set_password(pwd); u.save()
    tag = "CREATED" if created else "EXISTS "
    print(f"  [{tag}] {uname:15s}  role={role:12s}  password={pwd}")
print("\nDemo users ready.")
