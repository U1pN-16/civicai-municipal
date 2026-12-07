import getpass
import sys

from werkzeug.security import generate_password_hash

from . import db


def main():
    db.init_db()
    username = input("Admin username: ").strip().lower()
    if not username:
        sys.exit("Username is required.")
    pw = getpass.getpass("Password (min 8 chars): ")
    if len(pw) < 8 or pw != getpass.getpass("Confirm password: "):
        sys.exit("Passwords must match and be at least 8 characters.")

    h = generate_password_hash(pw)
    if db.get_user_by_name(username):
        db.set_password_and_role(username, h, "admin")
    else:
        db.create_user(username, h, "admin")
    print(f"Admin '{username}' is ready.")


if __name__ == "__main__":
    main()