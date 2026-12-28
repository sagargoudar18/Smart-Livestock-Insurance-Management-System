import unittest
import json
import os
import urllib.error
from io import BytesIO
from unittest.mock import MagicMock, patch

from app import app, db, configured_model_reply


class LivestockAppTests(unittest.TestCase):
    def setUp(self):
        app.config["TESTING"] = True
        self.client = app.test_client()

    def test_home_page(self):
        response = self.client.get("/")
        self.assertEqual(response.status_code, 200)
        self.assertIn(b"LivestockSure", response.data)

    def test_health_endpoint(self):
        response = self.client.get("/health")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json["status"], "healthy")

    def test_login_roles_and_claim_workflow_pages(self):
        for role, email, password in (
            ("farmer", "farmer@demo.com", "farmer123"),
            ("doctor", "doctor@demo.com", "doctor123"),
            ("admin", "admin@demo.com", "admin123"),
        ):
            with self.subTest(role=role):
                response = self.client.post(
                    f"/login/{role}",
                    data={"identifier": email, "password": password},
                    follow_redirects=False,
                )
                self.assertIn(response.status_code, (302, 303))
                self.client.get("/logout")

    def test_profile_menu_and_page_for_each_role(self):
        self.assertIn(self.client.get("/profile").status_code, (302, 303))
        for role, email, password, expected in (
            ("farmer", "farmer@demo.com", "farmer123", b"Farmer details"),
            ("doctor", "doctor@demo.com", "doctor123", b"Veterinary doctor details"),
            ("admin", "admin@demo.com", "admin123", b"Account details"),
        ):
            with self.subTest(role=role):
                self.client.post(
                    f"/login/{role}",
                    data={"identifier": email, "password": password},
                )
                page = self.client.get("/profile")
                self.assertEqual(page.status_code, 200)
                self.assertIn(b"Profile", page.data)
                self.assertIn(expected, page.data)
                self.client.get("/logout")

    def test_profile_picture_upload_displays_for_owner_only(self):
        from app import UPLOAD_DIR, User

        self.client.post(
            "/login/farmer",
            data={"identifier": "farmer@demo.com", "password": "farmer123"},
        )
        with app.app_context():
            farmer_user = User.query.filter_by(email="farmer@demo.com").first()
            original_picture = farmer_user.profile_picture
        picture_name = None
        try:
            response = self.client.post(
                "/profile",
                data={"profile_picture": (BytesIO(b"fake-jpeg-image"), "avatar.jpg", "image/jpeg")},
                content_type="multipart/form-data",
                follow_redirects=True,
            )
            self.assertEqual(response.status_code, 200)
            self.assertIn(b"Profile picture updated.", response.data)
            with app.app_context():
                farmer_user = User.query.filter_by(email="farmer@demo.com").first()
                picture_name = farmer_user.profile_picture
                self.assertTrue(picture_name)
            self.assertIn(f"/uploads/{picture_name}".encode(), response.data)
            image_response = self.client.get(f"/uploads/{picture_name}")
            self.assertEqual(image_response.status_code, 200)
            image_response.close()

            self.client.get("/logout")
            self.client.post(
                "/login/doctor",
                data={"identifier": "doctor@demo.com", "password": "doctor123"},
            )
            self.assertEqual(self.client.get(f"/uploads/{picture_name}").status_code, 404)
        finally:
            with app.app_context():
                farmer_user = User.query.filter_by(email="farmer@demo.com").first()
                farmer_user.profile_picture = original_picture
                db.session.commit()
            if picture_name:
                picture_path = os.path.join(UPLOAD_DIR, picture_name)
                if os.path.isfile(picture_path):
                    os.remove(picture_path)

    def test_profile_picture_rejects_unsupported_and_oversized_files(self):
        self.client.post(
            "/login/farmer",
            data={"identifier": "farmer@demo.com", "password": "farmer123"},
        )
        unsupported = self.client.post(
            "/profile",
            data={"profile_picture": (BytesIO(b"not an image"), "avatar.gif", "image/gif")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"Profile pictures must be JPG or PNG images.", unsupported.data)
        oversized = self.client.post(
            "/profile",
            data={"profile_picture": (BytesIO(b"x" * (5 * 1024 * 1024 + 1)), "avatar.jpg", "image/jpeg")},
            content_type="multipart/form-data",
            follow_redirects=True,
        )
        self.assertIn(b"Profile pictures must be 5 MB or smaller.", oversized.data)

    def test_farmer_assistant_registers_only_after_confirmation(self):
        self.client.post(
            "/login/farmer",
            data={"identifier": "farmer@demo.com", "password": "farmer123"},
        )
        before = self.client.post(
            "/api/farmer-assistant/chat",
            json={"message": "I want to register my buffalo", "language": "en"},
        )
        self.assertIn("Step 1", before.json["reply"])

        for answer in ("Murrah", "4 years", "Female", "skip", "white mark"):
            response = self.client.post(
                "/api/farmer-assistant/chat",
                json={"message": answer, "language": "en"},
            )
        self.assertIn("confirm", response.json["reply"].lower())

        from app import Animal, Farmer, Notification, User, db
        with app.app_context():
            farmer_id = Farmer.query.join(User).filter(User.email == "farmer@demo.com").first().id
            existing_ids = {row.animal_id for row in Animal.query.filter_by(farmer_id=farmer_id).all()}
        created = self.client.post(
            "/api/farmer-assistant/chat",
            json={"message": "confirm", "language": "en"},
        )
        self.assertIn("LIV-BUF-", created.json["reply"])
        self.assertIn("details:", created.json["reply"])
        with app.app_context():
            saved = Animal.query.filter_by(farmer_id=farmer_id).all()
            new_rows = [row for row in saved if row.animal_id not in existing_ids]
            self.assertEqual(len(new_rows), 1)
            db.session.delete(new_rows[0])
            Notification.query.filter(
                Notification.user_id == User.query.filter_by(email="farmer@demo.com").first().id,
                Notification.message.like("Animal LIV-BUF-% was registered successfully."),
            ).delete(synchronize_session=False)
            db.session.commit()

    def test_farmer_assistant_is_role_protected_and_reads_only_owned_data(self):
        denied = self.client.post(
            "/api/farmer-assistant/chat",
            json={"message": "what is my claim status?", "language": "en"},
        )
        self.assertIn(denied.status_code, (302, 401))
        self.client.post(
            "/login/farmer",
            data={"identifier": "farmer@demo.com", "password": "farmer123"},
        )
        ids = self.client.post(
            "/api/farmer-assistant/chat",
            json={"message": "What is my Animal ID?", "language": "en"},
        )
        self.assertIn("LIV-COW-2026-0001", ids.json["reply"])

    def test_scheme_registration_query_does_not_start_animal_flow(self):
        self.client.post(
            "/login/farmer",
            data={"identifier": "farmer@demo.com", "password": "farmer123"},
        )
        response = self.client.post(
            "/api/farmer-assistant/chat",
            json={"message": "How do I register for the NLM scheme?", "language": "en"},
        )
        self.assertIn("National Livestock Mission", response.json["reply"])
        self.assertNotIn("Enter the", response.json["reply"])

    def test_fifty_farmer_questions_receive_category_specific_solutions(self):
        from app import FARMER_ISSUE_CATEGORIES

        questions = {
            "Farmer Registration Issues": [
                ("My farmer registration is failing", "en"),
                ("I cannot sign up as a new farmer", "en"),
                ("Farmer registartion gives an error", "en"),
                ("ರೈತ ನೋಂದಣಿ ಆಗುತ್ತಿಲ್ಲ", "kn"),
                ("ರೈತ ಖಾತೆ ನೋಂದಣಿಯಲ್ಲಿ ದೋಷ", "kn"),
            ],
            "Login and Password Issues": [
                ("I cannot log in to my account", "en"),
                ("Password reset is not working", "en"),
                ("Wrong OTP error when I sign in", "en"),
                ("ಲಾಗಿನ್ ಆಗುತ್ತಿಲ್ಲ", "kn"),
                ("ಪಾಸ್ವರ್ಡ್ ಸಮಸ್ಯೆ ಇದೆ", "kn"),
            ],
            "Animal Registration Issues": [
                ("My cow registration is not working", "en"),
                ("I cannot register my buffallo", "en"),
                ("Ox details won't save", "en"),
                ("ನನ್ನ ಹಸು ನೋಂದಣಿ ಆಗುತ್ತಿಲ್ಲ", "kn"),
                ("ಪಶು ನೋಂದಣಿಯಲ್ಲಿ ದೋಷ", "kn"),
            ],
            "Animal ID Problems": [
                ("My Animal ID is missing", "en"),
                ("Cow ID failed to generate", "en"),
                ("Ear tag number is not showing", "en"),
                ("ಪಶು ಐಡಿ ಕಾಣುತ್ತಿಲ್ಲ", "kn"),
                ("ಗುರುತು ಸಂಖ್ಯೆ ಬಂದಿಲ್ಲ", "kn"),
            ],
            "Insurance Application Issues": [
                ("My insurance application keeps failing", "en"),
                ("I cannot apply for animal insurance", "en"),
                ("Policy submission gives an error", "en"),
                ("ವಿಮೆ ಅರ್ಜಿ ಆಗುತ್ತಿಲ್ಲ", "kn"),
                ("ಪ್ರೀಮಿಯಂ ಅರ್ಜಿಯಲ್ಲಿ ದೋಷ", "kn"),
            ],
            "Government Schemes and Subsidies": [
                ("Subsidy eligibility check shows an error", "en"),
                ("NLM scheme application is failing", "en"),
                ("KCC form will not submit", "en"),
                ("ಸಬ್ಸಿಡಿ ಅರ್ಜಿಯಲ್ಲಿ ಸಮಸ್ಯೆ", "kn"),
                ("ಯೋಜನೆ ಅರ್ಜಿ ಆಗುತ್ತಿಲ್ಲ", "kn"),
            ],
            "Insurance Claim Issues": [
                ("My insurance claim will not submit", "en"),
                ("Accident claim submission failed", "en"),
                ("My claim was rejected and I need help", "en"),
                ("ಕ್ಲೇಮ್ ಸಲ್ಲಿಕೆ ಆಗುತ್ತಿಲ್ಲ", "kn"),
                ("ನನ್ನ ವಿಮಾ ಕ್ಲೇಮ್‌ನಲ್ಲಿ ದೋಷ", "kn"),
            ],
            "Veterinary Doctor Visit Issues": [
                ("The doctor is not assigned to my claim", "en"),
                ("The vet didn't visit my farm", "en"),
                ("Inspection is not scheduled", "en"),
                ("ಪಶುವೈದ್ಯ ಭೇಟಿ ಆಗಿಲ್ಲ", "kn"),
                ("ವೈದ್ಯರ ಭೇಟಿ ವಿಳಂಬವಾಗಿದೆ", "kn"),
            ],
            "Document Upload Problems": [
                ("My animal photo upload is failing", "en"),
                ("PDF won't attach to my claim", "en"),
                ("I tried several times to upload a clear photograph of the animal, restarted the browser, and checked my connection, but the document upload gives an error and does not appear on the claim record. " * 8, "en"),
                ("ದಾಖಲೆ ಅಪ್‌ಲೋಡ್ ಆಗುತ್ತಿಲ್ಲ", "kn"),
                ("ಫೈಲ್ ಸ್ವೀಕರಿಸುತ್ತಿಲ್ಲ", "kn"),
            ],
            "Payment and Settlement Issues": [
                ("My claim payment is delayed", "en"),
                ("The bank transfer was not received", "en"),
                ("Settlement failed after claim approval", "en"),
                ("ಪಾವತಿ ಬಂದಿಲ್ಲ", "kn"),
                ("ಹಣ ಜಮಾ ಆಗಿಲ್ಲ", "kn"),
            ],
        }
        self.assertEqual(len(FARMER_ISSUE_CATEGORIES), len(questions))
        self.assertEqual(sum(len(items) for items in questions.values()), 50)
        self.client.post(
            "/login/farmer",
            data={"identifier": "farmer@demo.com", "password": "farmer123"},
        )
        for expected_category, examples in questions.items():
            for question, language in examples:
                with self.subTest(category=expected_category, question=question):
                    response = self.client.post(
                        "/api/farmer-assistant/chat",
                        json={"message": question, "language": language},
                    )
                    self.assertEqual(response.status_code, 200)
                    self.assertEqual(response.json.get("category"), expected_category)
                    self.assertIn("1.", response.json["reply"])
                    self.assertTrue(
                        "Did this solve it?" in response.json["reply"]
                        or "ಪರಿಹಾರವಾಯಿತೇ?" in response.json["reply"]
                    )

    def test_support_ticket_requires_confirmation_and_admin_can_respond(self):
        from app import SupportTicket, User, Notification, db
        self.client.post(
            "/login/farmer",
            data={"identifier": "farmer@demo.com", "password": "farmer123"},
        )
        messages = [
            "My buffalo registration is not working",
            "No",
            "No",
            "Yes",
            "The registration form rejects my animal details after I fill every field.",
        ]
        for message in messages:
            response = self.client.post(
                "/api/farmer-assistant/chat",
                json={"message": message, "language": "en"},
            )
        self.assertIn("confirm", response.json["reply"].lower())
        self.assertNotIn("SUP-", response.json["reply"])
        with app.app_context():
            previous_ticket_ids = {row.ticket_id for row in SupportTicket.query.all()}
        confirmed = self.client.post(
            "/api/farmer-assistant/chat",
            json={"message": "confirm", "language": "en"},
        )
        self.assertIn("SUP-", confirmed.json["reply"])

        with app.app_context():
            ticket = next(row for row in SupportTicket.query.all() if row.ticket_id not in previous_ticket_ids)
            ticket_pk = ticket.id
            ticket_code = ticket.ticket_id
        self.client.get("/logout")
        self.client.post(
            "/login/admin",
            data={"identifier": "admin@demo.com", "password": "admin123"},
        )
        dashboard = self.client.get("/admin/dashboard")
        self.assertIn(ticket_code.encode(), dashboard.data)
        response = self.client.post(
            f"/admin/support-tickets/{ticket_pk}/reply",
            data={"admin_response": "Please retry after refreshing the registration page.", "status": "Resolved"},
        )
        self.assertEqual(response.status_code, 302)
        with app.app_context():
            ticket = db.session.get(SupportTicket, ticket_pk)
            self.assertEqual(ticket.status, "Resolved")
            self.assertEqual(ticket.admin_response, "Please retry after refreshing the registration page.")
            farmer_id = User.query.filter_by(email="farmer@demo.com").first().id
            db.session.delete(ticket)
            Notification.query.filter(
                Notification.user_id.in_([
                    farmer_id,
                    User.query.filter_by(email="admin@demo.com").first().id,
                ]),
                Notification.message.like(f"%{ticket_code}%"),
            ).delete(synchronize_session=False)
            db.session.commit()

    def test_configured_model_auth_redaction_and_offline_fallback(self):
        response_mock = MagicMock()
        response_mock.__enter__.return_value = response_mock
        response_mock.read.return_value = b'{"choices":[{"message":{"content":"Helpful answer"}}]}'
        config = {
            "CHATBOT_API_URL": "https://provider.example/v1/chat/completions",
            "CHATBOT_API_KEY": "test-key-not-a-real-secret",
            "CHATBOT_MODEL": "granite-test",
        }
        with patch.dict(app.config, config):
            with patch("app.urllib.request.urlopen", return_value=response_mock) as urlopen:
                answer = configured_model_reply(
                    "Contact farmer@example.test at 9876543210 with 123456789012",
                    "en",
                )
            request_object = urlopen.call_args.args[0]
            self.assertEqual(request_object.get_header("Authorization"), "Bearer test-key-not-a-real-secret")
            sent_payload = json.loads(request_object.data.decode("utf-8"))
            sent_message = sent_payload["messages"][1]["content"]
            self.assertIn("[email]", sent_message)
            self.assertIn("[phone]", sent_message)
            self.assertIn("[identity number]", sent_message)
            self.assertNotIn("farmer@example.test", sent_message)
            self.assertEqual(answer, "Helpful answer")

        with self.client:
            self.client.post(
                "/login/farmer",
                data={"identifier": "farmer@demo.com", "password": "farmer123"},
            )
            with patch.dict(app.config, config):
                with patch("app.urllib.request.urlopen", side_effect=urllib.error.URLError("offline")):
                    fallback = self.client.post(
                        "/api/farmer-assistant/chat",
                        json={"message": "How can I care for livestock on a hot day?", "language": "en"},
                    )
        self.assertEqual(fallback.status_code, 200)
        self.assertIn("I can help with animal registration", fallback.json["reply"])


if __name__ == "__main__":
    unittest.main()
