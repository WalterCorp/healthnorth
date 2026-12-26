"""Tests de l'application accounts — erreurs de connexion et cookies sécurisés."""

import os
import runpy
from unittest import mock

from django.conf import settings
from django.contrib.auth import get_user_model
from django.test import Client, TestCase, override_settings
from django.urls import reverse

User = get_user_model()

# Début du message d'erreur de Django en français (identifiants incorrects)
INVALID_LOGIN_MESSAGE = 'et un mot de passe valides'


class LoginErrorDisplayTests(TestCase):
    """La page de connexion affiche les erreurs générales du formulaire."""

    @classmethod
    def setUpTestData(cls):
        """Crée un utilisateur de test."""
        cls.user = User.objects.create_user('login_user', password='pw-test-login-1')
        cls.url = reverse('login')

    def test_wrong_password_shows_error_alert(self):
        """Mauvais mot de passe : le formulaire est réaffiché avec une alerte rouge."""
        response = self.client.post(self.url, {'username': 'login_user', 'password': 'faux'})
        self.assertEqual(response.status_code, 200)
        self.assertContains(response, 'class="alert alert-danger')
        self.assertContains(response, INVALID_LOGIN_MESSAGE)
        self.assertNotIn('_auth_user_id', self.client.session)

    def test_unknown_username_shows_same_error(self):
        """Identifiant inexistant : même message, sans révéler si le compte existe."""
        response = self.client.post(self.url, {'username': 'inexistant', 'password': 'faux'})
        self.assertContains(response, INVALID_LOGIN_MESSAGE)

    def test_no_error_on_first_display(self):
        """Premier affichage de la page : aucune alerte d'erreur."""
        response = self.client.get(self.url)
        self.assertEqual(response.status_code, 200)
        self.assertNotContains(response, 'class="alert alert-danger')

    def test_valid_login_still_redirects(self):
        """Identifiants corrects : connexion et redirection vers l'accueil."""
        response = self.client.post(self.url, {'username': 'login_user', 'password': 'pw-test-login-1'})
        self.assertRedirects(response, reverse('home'))
        self.assertEqual(int(self.client.session['_auth_user_id']), self.user.pk)


def cookie_settings(debug):
    """Exécute settings.py avec la valeur de DEBUG donnée et retourne les réglages des cookies."""
    with mock.patch.dict(os.environ, {'DEBUG': debug}):
        values = runpy.run_path(str(settings.BASE_DIR / 'healthnorth' / 'settings.py'))
    names = ('SESSION_COOKIE_SECURE', 'CSRF_COOKIE_SECURE', 'SECURE_PROXY_SSL_HEADER')
    return {name: values[name] for name in names if name in values}


class SecureCookieTests(TestCase):
    """Cookies de session et CSRF réservés au HTTPS en production, connexion conservée partout."""

    @classmethod
    def setUpTestData(cls):
        """Crée un utilisateur de test."""
        cls.user = User.objects.create_user('cookie_user', password='pw-test-cookie-1')
        cls.url = reverse('login')

    def login(self, **headers):
        """Se connecte comme un navigateur, contrôle CSRF actif, et retourne le client et la réponse."""
        client = Client(enforce_csrf_checks=True)
        client.get(self.url, **headers)
        response = client.post(self.url, {
            'username': 'cookie_user', 'password': 'pw-test-cookie-1',
            'csrfmiddlewaretoken': client.cookies['csrftoken'].value,
        }, **headers)
        return client, response

    def test_settings_depend_on_debug(self):
        """DEBUG=False : cookies sécurisés et en-tête du proxy ; DEBUG=True : réglages par défaut."""
        self.assertEqual(cookie_settings('False'), {
            'SESSION_COOKIE_SECURE': True,
            'CSRF_COOKIE_SECURE': True,
            'SECURE_PROXY_SSL_HEADER': ('HTTP_X_FORWARDED_PROTO', 'https'),
        })
        self.assertEqual(cookie_settings('True'), {})

    def test_production_login_sets_secure_cookies(self):
        """Réglages de production, derrière le proxy : connexion réussie, cookies « Secure »."""
        with override_settings(**cookie_settings('False')):
            client, response = self.login(
                HTTP_HOST='healthnorth.onrender.com', HTTP_X_FORWARDED_PROTO='https',
                HTTP_REFERER='https://healthnorth.onrender.com' + self.url,
            )
        self.assertEqual(response.status_code, 302)
        for name in ('sessionid', 'csrftoken'):
            with self.subTest(cookie=name):
                self.assertTrue(client.cookies[name]['secure'])

    def test_local_login_works_over_http(self):
        """Réglages locaux (DEBUG=True), en HTTP : connexion réussie, cookies sans « Secure »."""
        with override_settings(**cookie_settings('True')):
            client, response = self.login()
        self.assertEqual(response.status_code, 302)
        for name in ('sessionid', 'csrftoken'):
            with self.subTest(cookie=name):
                self.assertFalse(client.cookies[name]['secure'])
