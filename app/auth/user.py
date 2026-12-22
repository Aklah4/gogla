from bson import ObjectId
from bson.errors import InvalidId
from flask_login import UserMixin

from app.extensions import login_manager
from app.models import StaffAccount


class StaffUser(UserMixin):
    def __init__(self, document):
        self.id = str(document["_id"])
        self.email = document["email"]
        self.name = document.get("name", "")
        self.role = document.get("role", "editor")
        self.active = document.get("active", True)

    @property
    def is_active(self):
        return self.active


@login_manager.user_loader
def load_user(user_id):
    try:
        object_id = ObjectId(user_id)
    except (InvalidId, TypeError):
        return None
    document = StaffAccount.collection().find_one(
        {"_id": object_id, "active": True}
    )
    return StaffUser(document) if document else None
