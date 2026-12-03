import os
import unittest
from unittest.mock import patch

from cryptography.fernet import Fernet
from fastapi import HTTPException

from app.privacy import decrypt_contact, encrypt_contact
from app.schemas import StudentCreate


class ContactPrivacyTests(unittest.TestCase):
    def test_contact_values_are_encrypted_and_require_key(self):
        key = Fernet.generate_key().decode()
        with patch.dict(os.environ, {"PII_ENCRYPTION_KEY": key}):
            encrypted = encrypt_contact("person@example.test")
            self.assertNotEqual(encrypted, "person@example.test")
            self.assertEqual(decrypt_contact(encrypted), "person@example.test")

        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(HTTPException) as error:
                encrypt_contact("person@example.test")
        self.assertEqual(error.exception.status_code, 503)

    def test_contact_fields_require_consent(self):
        values = {
            "id": "student-1",
            "name": "Student One",
            "institution_id": "hei-1",
            "program_id": "program-1",
            "year_level": 1,
            "gpa": 2.0,
            "attendance": 90,
            "milestones": 3,
            "contact_email": "student@example.test",
        }
        with self.assertRaises(ValueError):
            StudentCreate.model_validate(values)


if __name__ == "__main__":
    unittest.main()
