import getpass

from app import create_app
from app.models import StaffAccount


def main():
    app = create_app()
    email = input("Admin username or email: ").strip().lower()
    if not email or len(email) > 254:
        raise SystemExit("Username or email must contain 1 to 254 characters.")
    name = input("Admin name: ").strip()
    password = getpass.getpass("Admin password (minimum 12 characters): ")
    if len(password) < 12:
        raise SystemExit("Password must contain at least 12 characters.")
    account = StaffAccount.for_seed(email, name, password).to_document()
    with app.app_context():
        result = StaffAccount.collection().update_one(
            {"email": account["email"]},
            {"$setOnInsert": account},
            upsert=True,
        )
    if result.upserted_id is None:
        print(
            "An account with that username or email already exists; "
            "its password was not changed."
        )
    else:
        print("Admin account created.")


if __name__ == "__main__":
    main()
