from django.test import TestCase
from django.urls import reverse


class LoginPasswordToggleTests(TestCase):
    def test_hidden_password_shows_struck_eye_control(self):
        response = self.client.get(reverse("login"))

        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'type="password"')
        self.assertContains(response, 'class="eye-slash"')
        self.assertContains(response, 'aria-pressed="false"')
        self.assertContains(response, "login.css?v=4")
