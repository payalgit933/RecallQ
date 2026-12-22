"""Authentication, sessions, CSRF and account management."""

import unittest

from helpers import DatabaseTestCase, sample


class RegistrationTests(DatabaseTestCase):

    def test_register_logs_in_and_hashes_password(self):
        response = self.register()
        self.assertEqual(response.status_code, 302)
        self.assertTrue(response.headers["Location"].endswith("/workspace"))
        self.assertEqual(self.client.get("/workspace").status_code, 200)

        user = self.app.config["STORAGE"].get_user_by_email("ASHA@example.com")
        self.assertIsNotNone(user)
        self.assertNotIn(self.PASSWORD, user["password_hash"])
        self.assertTrue(user["password_hash"].startswith(("scrypt:", "pbkdf2:")))

    def test_duplicate_email_case_insensitive(self):
        self.register()
        other = self.new_client()
        response = self.register(email="Asha@Example.com", client=other)
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"already exists", response.data)

    def test_validation_errors(self):
        cases = [
            {"email": "not-an-email"},
            {"password": "short1"},
            {"password": "onlyletterspassword"},
            {"name": "   "},
        ]
        for case in cases:
            with self.subTest(case=case):
                response = self.register(
                    email=case.get("email", "x@example.com"),
                    name=case.get("name", "X"),
                    password=case.get("password"),
                    client=self.new_client(),
                )
                self.assertEqual(response.status_code, 400)

    def test_mismatched_confirmation(self):
        client = self.new_client()
        response = client.post("/register", data={
            "display_name": "A", "email": "a@example.com",
            "password": "Recall-Pass-123", "confirm_password": "Different-123",
            "csrf_token": self.csrf(client),
        })
        self.assertEqual(response.status_code, 400)
        self.assertIn(b"do not match", response.data)


class LoginTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()
        self.client = self.new_client()

    def test_login_and_logout(self):
        response = self.login()
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/workspace").status_code, 200)

        response = self.client.post("/logout", data={"csrf_token": self.csrf()})
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/workspace").status_code, 302)

    def test_wrong_password(self):
        response = self.login(password="Wrong-Pass-999")
        self.assertEqual(response.status_code, 401)
        self.assertIn(b"Incorrect e-mail or password", response.data)

    def test_unknown_email_same_message(self):
        response = self.login(email="nobody@example.com")
        self.assertEqual(response.status_code, 401)
        self.assertIn(b"Incorrect e-mail or password", response.data)

    def test_throttle_after_repeated_failures(self):
        for _ in range(5):
            self.login(password="Wrong-Pass-999")
        response = self.login()  # even the right password is refused now
        self.assertEqual(response.status_code, 429)

    def test_remember_me_sets_persistent_cookie(self):
        response = self.login(remember=True)
        cookie = response.headers.get("Set-Cookie", "")
        self.assertIn("Expires=", cookie)
        self.assertIn("HttpOnly", cookie)

    def test_open_redirect_blocked(self):
        client = self.new_client()
        token = self.csrf(client)
        response = client.post("/login?next=https://evil.example/", data={
            "email": "asha@example.com", "password": self.PASSWORD, "csrf_token": token,
        })
        self.assertTrue(response.headers["Location"].endswith("/workspace"))

        client = self.new_client()
        token = self.csrf(client)
        response = client.post("/login?next=/files", data={
            "email": "asha@example.com", "password": self.PASSWORD, "csrf_token": token,
        })
        self.assertTrue(response.headers["Location"].endswith("/files"))


class AccessControlTests(DatabaseTestCase):

    def test_pages_redirect_and_apis_return_401(self):
        self.assertEqual(self.client.get("/").status_code, 200)
        page = self.client.get("/workspace")
        self.assertEqual(page.status_code, 302)
        self.assertIn("/login", page.headers["Location"])

        for url in ("/files", "/search?q=x", "/search-history", "/api/stats",
                    "/api/timeline", "/document/abc.pdf"):
            with self.subTest(url=url):
                response = self.client.get(url)
                self.assertEqual(response.status_code, 401)
                self.assertIn("error", response.get_json())

    def test_csrf_required_for_state_changes(self):
        self.register()
        no_token = self.client.post("/upload", data={})
        self.assertEqual(no_token.status_code, 400)
        self.assertIn("session expired", no_token.get_json()["error"])

        wrong = self.client.delete("/search-history", headers={"X-CSRF-Token": "nope"})
        self.assertEqual(wrong.status_code, 400)

        login_without_token = self.new_client().post(
            "/login", data={"email": "asha@example.com", "password": self.PASSWORD}
        )
        self.assertEqual(login_without_token.status_code, 400)

    def test_security_headers(self):
        response = self.client.get("/login")
        self.assertEqual(response.headers["X-Frame-Options"], "DENY")
        self.assertEqual(response.headers["X-Content-Type-Options"], "nosniff")
        self.assertIn("default-src 'self'", response.headers["Content-Security-Policy"])


class AccountTests(DatabaseTestCase):

    def setUp(self):
        super().setUp()
        self.register()

    def test_update_display_name(self):
        response = self.client.post("/account/profile", data={
            "display_name": "Asha Verma", "csrf_token": self.csrf(),
        })
        self.assertEqual(response.status_code, 302)
        page = self.client.get("/account")
        self.assertIn(b"Asha Verma", page.data)

    def test_change_password_signs_out_other_sessions(self):
        other = self.new_client()
        self.login(client=other)
        self.assertEqual(other.get("/api/stats").status_code, 200)

        response = self.client.post("/account/password", data={
            "current_password": self.PASSWORD,
            "new_password": "Brand-New-456",
            "confirm_password": "Brand-New-456",
            "csrf_token": self.csrf(),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/api/stats").status_code, 200)
        self.assertEqual(other.get("/api/stats").status_code, 401)

        fresh = self.new_client()
        self.assertEqual(self.login(client=fresh).status_code, 401)
        self.assertEqual(self.login(password="Brand-New-456", client=fresh).status_code, 302)

    def test_change_password_rejects_wrong_current(self):
        self.client.post("/account/password", data={
            "current_password": "Nope-123456", "new_password": "Brand-New-456",
            "confirm_password": "Brand-New-456", "csrf_token": self.csrf(),
        })
        self.assertEqual(self.login(client=self.new_client()).status_code, 302)

    def test_delete_account_removes_everything(self):
        self.upload(sample("Software_Engineering_Lecture_Notes.txt"))
        self.api("POST", "/search", json={"query": "agile"})

        refused = self.client.post("/account/delete", data={
            "password": self.PASSWORD, "confirmation": "nope", "csrf_token": self.csrf(),
        })
        self.assertEqual(refused.status_code, 302)
        self.assertEqual(self.client.get("/api/stats").status_code, 200)

        response = self.client.post("/account/delete", data={
            "password": self.PASSWORD, "confirmation": "DELETE", "csrf_token": self.csrf(),
        })
        self.assertEqual(response.status_code, 302)
        self.assertEqual(self.client.get("/api/stats").status_code, 401)

        from database.connection import get_connection

        with get_connection() as conn, conn.cursor() as cur:
            for table in ("users", "documents", "document_chunks",
                          "search_history", "processing_events"):
                cur.execute(f"SELECT COUNT(*) FROM {table}")
                self.assertEqual(cur.fetchone()[0], 0, table)


if __name__ == "__main__":
    unittest.main()
